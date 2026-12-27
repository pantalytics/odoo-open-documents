# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import re
from datetime import timedelta

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import HttpCase, tagged

from .test_share import CONTENT, ShareCase


@tagged("post_install", "-at_install")
class TestRequests(ShareCase, HttpCase):
    def ask(self, by=None, send=True, **values):
        values = {
            "name": "Contract",
            "partner_id": self.guest.id,
            "directory_id": self.top.id,
            **values,
        }
        one = self.env["pan.documents.request"].with_user(by or self.editor)
        one = one.create(values)
        if send:
            one.action_send()
        return one

    def url(self, one):
        self.env.flush_all()
        return one._pan_url().partition(one.get_base_url())[2]

    def send(self, url, name="scan.PDF", content=b"%PDF-1.4 x"):
        page = self.url_open("/web/login")
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        done = self.url_open(
            url, data={"csrf_token": csrf}, files=[("ufile", (name, content))]
        )
        self.env.invalidate_all()
        return done

    def test_from_the_question_to_the_file(self):
        tag = self.env["dms.tag"].create({"name": "Legal"})
        due = fields.Date.today() + timedelta(days=5)
        last = self.env["mail.mail"].sudo().search([], order="id desc", limit=1).id or 0
        one = self.ask(
            due_date=due, message="Both <pages>", tag_ids=[Command.set(tag.ids)]
        )
        place = one.file_id
        self.assertEqual((one.state, place.name), ("open", "Contract"))
        self.assertTrue(place.pan_requested)
        self.assertEqual(place.tag_ids, tag)
        self.assertEqual(one.activity_ids.user_id, self.editor)
        mail = self.env["mail.mail"].sudo().search([("id", ">", last)])
        mail = mail.filtered(lambda m: m.recipient_ids == self.guest)
        url = self.url(one)
        self.assertIn(url, mail.body_html)
        self.assertFalse(mail.model or mail.res_id)
        bodies = "".join(one.sudo().message_ids.mapped(lambda m: str(m.body)))
        self.assertNotIn(one.sudo().access_token, bodies)

        page = self.url_open(url)
        self.assertIn("Contract", page.text)
        self.assertIn("Both &lt;pages&gt;", page.text)
        done = self.send(url)
        self.assertIn("was received", done.text)
        self.assertEqual(one.state, "received")
        self.assertEqual(one.file_id, place)
        self.assertEqual(place.name, "Contract.PDF")
        self.assertEqual(base64.b64decode(place.content), b"%PDF-1.4 x")
        self.assertEqual(place.pan_partner_id, self.guest)
        self.assertEqual(place.pan_owner_id, self.editor)
        self.assertFalse(place.pan_requested)
        self.assertFalse(one.activity_ids)
        told = self.env["mail.message"].search(
            [("notified_partner_ids", "in", self.editor.partner_id.ids)], limit=1
        )
        self.assertIn("Contract.PDF came in", told.body)
        # Once.
        self.assertIn("has ended", self.url_open(url).text)
        self.assertIn("has ended", self.send(url, "x.txt", b"other").text)
        self.assertEqual(base64.b64decode(place.content), b"%PDF-1.4 x")

    def test_the_link_opens_nothing_else(self):
        one = self.ask()
        token = one.sudo().access_token
        other = self.ask(name="Other")
        for path in (
            f"/documents/request/{one.id}/wrong",
            f"/documents/request/{other.id}/{token}",
            f"/documents/request/999999/{token}",
        ):
            self.env.flush_all()
            self.assertIn("has ended", self.url_open(path).text)
            self.assertIn("has ended", self.send(path).text)
        for path in (
            f"/my/dms/directory/{self.top.id}?access_token={token}",
            f"/my/dms/file/{self.file.id}/download?access_token={token}",
        ):
            self.assertNotIn("Team.txt", self.url_open(path).text)
        self.assertEqual({one.state, other.state}, {"open"})

    def test_it_ends(self):
        one = self.ask(due_date=fields.Date.today())
        url = self.url(one)
        with freeze_time(fields.Datetime.now() + timedelta(days=31)):
            self.assertFalse(one._pan_link_runs())
        one.action_cancel()
        self.assertFalse(one.file_id)
        self.assertFalse(one.activity_ids)
        self.env.flush_all()
        self.assertIn("has ended", self.send(url).text)
        one.action_send()
        self.assertNotEqual(self.url(one), url)
        self.assertIn("has ended", self.send(url).text)
        self.assertIn("was received", self.send(self.url(one)).text)
        # Asked again after it came: the first one stays.
        first = one.file_id
        one.action_send()
        self.assertEqual(one.state, "open")
        self.assertIn("was received", self.send(self.url(one), content=b"2").text)
        self.assertNotEqual(one.file_id, first)
        self.assertEqual(base64.b64decode(first.content), b"%PDF-1.4 x")

    def test_what_is_not_taken(self):
        one = self.ask()
        params = self.env["ir.config_parameter"].sudo()
        params.set_param("dms.forbidden_extensions", "exe")
        url = self.url(one)
        self.assertIn("not allowed", self.send(url, "x.exe", b"MZ").text)
        self.assertIn("Choose a file", self.send(url, "x.txt", b"").text)
        params.set_param("dms.binary_max_size", "1")
        self.env.flush_all()
        big = self.send(url, "x.txt", b"x" * (1024 * 1024 + 1))
        self.assertIn("larger than 1 MB", big.text)
        self.assertEqual(one.state, "open")

    def test_a_place_that_moved_or_is_gone(self):
        one, two, three = self.ask(), self.ask(name="Two"), self.ask(name="Three")
        one.file_id.directory_id = self.sub
        two.file_id.unlink()
        three.file_id.active = False
        for request in (one, two, three):
            self.assertIn("was received", self.send(self.url(request)).text)
        self.assertEqual(one.file_id.directory_id, self.sub)
        self.assertEqual(two.file_id.directory_id, self.top)
        self.assertTrue(three.file_id.active)

    def test_the_name_is_taken(self):
        self.file.name = "Contract.pdf"
        one = self.ask()
        self.send(self.url(one), "a.pdf")
        self.assertEqual(one.file_id.name, "Contract(1).pdf")
        self.assertEqual(self.file.content, CONTENT)

    def test_a_colleague_puts_it_there(self):
        one = self.ask()
        one.file_id.with_user(self.editor).content = CONTENT
        self.assertEqual(one.state, "received")
        self.assertFalse(one.sudo().access_token)

    def test_who_asks(self):
        for user in (self.viewer, self.other):
            with self.assertRaises(AccessError), self.env.cr.savepoint():
                self.ask(by=user)
        for user in (self.plain, self.portal, self.public):
            with self.assertRaises(AccessError):
                self.env["pan.documents.request"].with_user(user).create(
                    {"name": "x", "partner_id": self.guest.id}
                )
        self.guest.email = False
        with self.assertRaises(UserError):
            self.ask()

    def test_by_rpc(self):
        one = self.ask()
        self.assertTrue(one.with_user(self.viewer).has_access("read"))
        self.assertFalse(one.with_user(self.other).has_access("read"))
        self.assertFalse(one.with_user(self.manager).has_access("read"))
        for user in (self.viewer, self.other, self.manager, self.portal):
            for method in ("action_cancel", "action_remind", "action_send"):
                with self.assertRaises(AccessError):
                    getattr(one.with_user(user), method)()
        for values in (
            {"file_id": self.file.id},
            {"state": "received"},
            {"access_token": "x"},
            {"user_id": self.viewer.id},
            {"directory_id": self.sub.id},
            {"partner_id": self.portal.partner_id.id},
            {"sent_date": "2030-01-01"},
        ):
            with self.assertRaises(AccessError):
                one.write(values)
        Request = self.env["pan.documents.request"].with_user(self.editor)
        with self.assertRaises(AccessError):
            Request.create(
                {
                    "name": "x",
                    "partner_id": self.guest.id,
                    "directory_id": self.top.id,
                    "file_id": self.file.id,
                }
            )
        sly = Request.with_context(
            default_file_id=self.file.id, default_state="open", default_user_id=2
        ).create(
            {"name": "x", "partner_id": self.guest.id, "directory_id": self.top.id}
        )
        self.assertEqual((sly.state, sly.user_id), ("draft", self.editor))
        self.assertFalse(sly.file_id)
        with self.assertRaises(AccessError):
            one.read(["access_token"])
        with self.assertRaises(UserError):
            one.unlink()

    def test_reminders(self):
        today = fields.Date.today()
        mails = self.env["mail.mail"].sudo()

        def reminded(one):
            return mails.search_count(
                [("subject", "=", f"Reminder: {one.name}"), ("body_html", "ilike", "a")]
            )

        off = self.ask(name="Off", due_date=today + timedelta(days=3))
        on = self.ask(name="On", due_date=today + timedelta(days=3), reminder_days=2)
        cron = self.env.ref("pan_documents.cron_request_reminder").sudo()
        cron.method_direct_trigger()
        self.assertFalse(reminded(on))
        with freeze_time(fields.Datetime.now() + timedelta(days=1)):
            for _twice in range(2):
                self.env["pan.documents.request"]._cron_remind()
        self.assertEqual((reminded(on), reminded(off)), (1, 0))
        off.action_remind()
        self.assertEqual(reminded(off), 1)

    def test_filters(self):
        today = fields.Date.today()
        late = self.ask(name="Late", due_date=today - timedelta(days=1))
        fresh = self.ask(name="Fresh", due_date=today)
        Request = self.env["pan.documents.request"].with_user(self.editor)
        found = Request.search([("is_late", "=", True)])
        self.assertIn(late, found)
        self.assertNotIn(fresh, found)
        self.assertNotIn(late, Request.search([("is_late", "=", False)]))
        self.assertEqual((late.is_late, fresh.is_late), (True, False))
        self.assertTrue(late._pan_link_runs())

    def test_for_a_record(self):
        partner = self.company()
        self.editor.group_ids += self.env.ref("base.group_partner_manager")
        actions = self.env["ir.actions.actions"].with_user(self.editor)
        names = [a["name"] for a in actions.get_bindings("res.partner")["action"]]
        self.assertIn("Request Document", names)
        one = self.ask(directory_id=False, res_model="res.partner", res_id=partner.id)
        folder = self.folder_of(partner)
        self.assertEqual(one.file_id.directory_id, folder)
        self.assertFalse(
            self.env["ir.attachment"].search(
                [("res_model", "=", "res.partner"), ("res_id", "=", partner.id)]
            )
        )
        self.assertIn("was received", self.send(self.url(one)).text)
        attachment = self.env["ir.attachment"].search(
            [("res_model", "=", "res.partner"), ("res_id", "=", partner.id)]
        )
        self.assertEqual(attachment.raw, b"%PDF-1.4 x")
        self.assertEqual(one.file_id.attachment_id, attachment)
        self.assertEqual(folder.file_ids.mapped("name"), ["Contract.PDF"])

        again = self.ask(directory_id=False, res_model="res.partner", res_id=partner.id)
        twin = self.company("Twin")
        self.env["base.partner.merge.automatic.wizard"].create({})._merge(
            (partner | twin).ids, twin
        )
        self.assertEqual(again.res_id, twin.id)
        self.assertIn("was received", self.send(self.url(again)).text)
        self.assertEqual(again.file_id.directory_id, self.folder_of(twin))

    def test_for_a_record_of_another_app(self):
        """A product, when Products keeps its files here. Not a variant: that has
        no folder of its own."""
        if "product.template" not in self.env:
            self.skipTest("pan_documents: Products is not installed")
        App = self.env["pan.documents.app"]
        self.editor.group_ids += self.env.ref("product.group_product_manager")
        product = self.env["product.template"].create({"name": "Chair"})
        values = {
            "directory_id": False,
            "res_model": "product.template",
            "res_id": product.id,
        }
        app = App.search([("model", "=", "product.template")])
        app.enabled = False
        with self.assertRaises(UserError):
            self.ask(**values)
        app.enabled = True
        one = self.ask(**values)
        self.assertEqual(one.record_ref, product)
        self.assertIn("was received", self.send(self.url(one)).text)
        attachment = self.env["ir.attachment"].search(
            [("res_model", "=", "product.template"), ("res_id", "=", product.id)]
        )
        self.assertEqual(attachment.raw, b"%PDF-1.4 x")
        self.assertEqual(one.file_id.attachment_id, attachment)
        self.assertEqual(one.file_id.directory_id.res_id, product.id)
        self.assertEqual(self.File.search_count([("name", "=", "Contract.PDF")]), 1)
        variant = product.product_variant_id
        with self.assertRaises(UserError):
            self.ask(directory_id=False, res_model=variant._name, res_id=variant.id)

    def test_a_record_that_is_gone(self):
        self.editor.group_ids += self.env.ref("base.group_partner_manager")
        partner = self.company()
        one = self.ask(directory_id=False, res_model="res.partner", res_id=partner.id)
        partner.unlink()
        self.assertIn("has ended", self.send(self.url(one)).text)

    def test_only_records_with_a_folder_one_may_change(self):
        with self.assertRaises(UserError):
            self.ask(directory_id=False, res_model="res.users", res_id=2)
        with self.assertRaises(AccessError):
            self.ask(
                directory_id=False,
                res_model="res.partner",
                res_id=self.company().id,
            )

    def test_the_place_is_not_for_visitors(self):
        self.ask()
        key = self.top.with_user(self.editor).get_portal_url().partition("token=")[2]
        self.env.flush_all()
        page = self.url_open(f"/my/dms/directory/{self.top.id}?access_token={key}")
        self.assertIn("Team.txt", page.text)
        self.assertNotIn("Contract", page.text)

    def test_page_in_the_language_of_who_is_asked(self):
        self.env["res.lang"]._activate_lang("nl_NL")
        self.env["ir.module.module"].search(
            [("name", "=", "pan_documents")]
        )._update_translations(["nl_NL"])
        self.guest.lang = "nl_NL"
        one = self.ask()
        self.assertIn("Aangevraagd door", self.url_open(self.url(one)).text)
        self.assertIn("is ontvangen", self.send(self.url(one)).text)
