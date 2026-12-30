# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
from urllib.parse import parse_qs, urlparse

from lxml import etree

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import HttpCase, new_test_user, tagged

from .common import DocumentsCase

CONTENT = base64.b64encode(b"payslip")


def token_of(url):
    return parse_qs(urlparse(url).query)["access_token"][0]


def only_ids(records):
    return [Command.set(records.ids)]


class LinkCase(DocumentsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.reader = new_test_user(cls.env, login="ln_reader", groups="base.group_user")
        Group = cls.env["dms.access.group"]
        every = Group.create(
            {
                "name": "Every colleague",
                "group_ids": [Command.set(cls.env.ref("base.group_user").ids)],
            }
        )
        closed = Group.create({"name": "Pay"})
        cls.shared = cls.Directory.create(
            {
                "name": "Shared",
                "parent_id": cls.folder(cls, "company").id,
                "inherit_group_ids": False,
                "group_ids": [Command.set(every.ids)],
            }
        )
        cls.open_sub = cls.Directory.create(
            {"name": "Zopen sub", "parent_id": cls.shared.id}
        )
        cls.closed_sub = cls.Directory.create(
            {
                "name": "Payroll secret",
                "parent_id": cls.shared.id,
                "inherit_group_ids": False,
                "group_ids": [Command.set(closed.ids)],
            }
        )
        cls.below_closed = cls.Directory.create(
            {"name": "Below", "parent_id": cls.closed_sub.id}
        )
        cls.files = {
            folder: cls.File.create(
                {
                    "name": f"{folder.name}.txt",
                    "directory_id": folder.id,
                    "content": CONTENT,
                }
            )
            for folder in (
                cls.shared,
                cls.open_sub,
                cls.closed_sub,
                cls.below_closed,
            )
        }
        cls.env.flush_all()


class TestLinks(LinkCase):
    def test_a_link_stops_at_a_closed_folder(self):
        with self.assertRaises(AccessError):  # only who may share it
            self.shared.with_user(self.reader).get_portal_url()
        token = token_of(self.shared.get_portal_url())
        public = self.env.ref("base.public_user")
        for folder, dms_file in self.files.items():
            opens = folder in (self.shared, self.open_sub)
            folder, dms_file = folder.with_user(public), dms_file.with_user(public)
            self.assertEqual(folder.check_access_token(token), opens, folder.id)
            self.assertEqual(dms_file.check_access_token(token), opens)
            self.assertEqual(dms_file._can_return_content("content", token), opens)

    def test_the_link_of_a_closed_folder_opens_that_folder(self):
        token = token_of(self.closed_sub.get_portal_url())
        self.assertTrue(self.closed_sub.check_access_token(token))
        self.assertTrue(self.files[self.below_closed].check_access_token(token))
        self.assertFalse(self.files[self.shared].check_access_token(token))

    def test_no_link_into_the_folder_of_a_record(self):
        partner = self.company()
        partner.message_post(
            body="x",
            attachments=[("margin.txt", b"our margin")],
            subtype_xmlid="mail.mt_note",
        )
        folder = self.folder_of(partner)
        dms_file = folder.file_ids
        self.assertTrue(dms_file)
        # Links of an earlier version are in the database.
        folder.access_token = "of-the-folder"
        folder.parent_id.access_token = "of-customers"
        dms_file.access_token = "of-the-file"
        for token in ("of-the-folder", "of-customers", "of-the-file"):
            self.assertFalse(folder.check_access_token(token))
            self.assertFalse(dms_file.check_access_token(token))
        for one in (folder, dms_file):
            self.assertTrue(one.access_warning)
            with self.assertRaises(UserError):
                one.get_portal_url()
        self.assertFalse(self.shared.access_warning)

    def test_a_link_does_not_open_another_company(self):
        other = self.env["res.company"].create({"name": "Second Company"})
        token = token_of(self.shared.get_portal_url())
        self.files[self.shared].pan_company_id = other
        self.open_sub.pan_company_id = other
        self.assertFalse(self.files[self.shared].check_access_token(token))
        self.assertFalse(self.open_sub.check_access_token(token))
        self.assertFalse(self.files[self.open_sub].check_access_token(token))

    def test_an_archived_file_is_closed(self):
        dms_file = self.files[self.shared]
        folder_token = token_of(self.shared.get_portal_url())
        token = token_of(dms_file.get_portal_url())
        dms_file.action_archive()
        self.assertFalse(dms_file.check_access_token(folder_token))
        self.assertFalse(dms_file.check_access_token(token))
        dms_file.action_unarchive()
        self.assertTrue(dms_file.check_access_token(token))

    def test_a_storage_for_one_company(self):
        """Every link in the storage ends, and not when it was for that
        company already or opens again."""
        other = self.env["res.company"].create({"name": "Second Company"})
        storage = self.shared.storage_id
        shared = (self.shared, self.open_sub, self.files[self.open_sub])
        for own, company, ends in (
            (False, other, True),
            (False, self.env.company, True),
            (self.env.company, self.env.company, False),
            (self.env.company, other, True),
        ):
            self.shared.pan_company_id = own
            for one in shared:
                one.get_portal_url()
            storage.company_id = company
            for one in shared:
                self.assertEqual(not one.access_token, ends, (own, company, one))
            for one in shared:
                one.get_portal_url()
            storage.company_id = False
            self.assertTrue(all(one.access_token for one in shared))

    def test_a_link_ends(self):
        dms_file = self.files[self.shared]
        today = fields.Date.context_today(dms_file)
        for one, inside in ((dms_file, dms_file), (self.shared, self.open_sub)):
            token = token_of(one.get_portal_url())
            one.pan_link_until = today
            self.assertTrue(inside.check_access_token(token))
            self.assertFalse(one.access_warning)
            one.pan_link_until = fields.Date.subtract(today, days=1)
            self.assertFalse(inside.check_access_token(token))
            self.assertTrue(one.access_warning)
            one.pan_link_until = False
            self.assertTrue(inside.check_access_token(token))

    def test_stop_sharing(self):
        token = token_of(self.shared.get_portal_url())
        self.shared.pan_link_until = "2020-01-01"
        with self.assertRaises(AccessError):
            self.shared.with_user(self.reader).action_pan_stop_sharing()
        self.shared.action_pan_stop_sharing()
        self.assertFalse(self.shared.check_access_token(token))
        self.assertFalse(self.shared.check_access_token(False))
        again = token_of(self.shared.get_portal_url())
        self.assertNotEqual(again, token)
        self.assertTrue(self.shared.check_access_token(again))

    def test_a_link_ends_when_access_narrows(self):
        group = self.env["dms.access.group"]
        few = group.create(
            {"name": "Few", "explicit_user_ids": [Command.set(self.reader.ids)]}
        )
        dms_file, inside = self.files[self.shared], self.files[self.open_sub]
        other = self.env["res.company"].create({"name": "Second Company"})
        only = {"pan_access_group_ids": [Command.set(few.ids)]}
        to_closed = {"directory_id": self.closed_sub.id}
        ways = {
            "only for": (dms_file, dms_file, only),
            "moved": (dms_file, dms_file, to_closed),
            "company": (dms_file, dms_file, {"pan_company_id": other.id}),
            "groups": (self.shared, self.shared, {"group_ids": only_ids(few)}),
            "groups above, file": (self.shared, inside, {"group_ids": only_ids(few)}),
            "own groups": (self.open_sub, self.open_sub, {"inherit_group_ids": False}),
            "folder moved": (
                self.open_sub,
                inside,
                {"parent_id": self.closed_sub.id},
            ),
            "company above": (self.shared, inside, {"pan_company_id": other.id}),
        }
        for way, (changed, linked, values) in ways.items():
            with self.subTest(way), self.env.cr.savepoint() as savepoint:
                token = token_of(linked.get_portal_url())
                linked.pan_link_until = "2099-01-01"
                messages = linked.message_ids
                changed.write(values)
                self.assertFalse(linked.access_token)
                self.assertFalse(linked.pan_link_until)
                self.assertFalse(linked.check_access_token(token))
                notes = (linked.message_ids - messages).mapped("body")
                self.assertEqual(
                    sum("Link ended: access changed." in note for note in notes), 1
                )
                savepoint.rollback()
                self.env.invalidate_all()

    def test_a_link_ends_when_a_group_goes(self):
        token = token_of(self.shared.get_portal_url())
        self.shared.group_ids.unlink()
        self.assertFalse(self.shared.access_token)
        self.assertFalse(self.shared.check_access_token(token))

    def test_a_link_stays_when_nobody_loses_access(self):
        dms_file = self.files[self.shared]
        token = token_of(dms_file.get_portal_url())
        every = self.shared.group_ids
        dms_file.directory_id = self.open_sub
        dms_file.write({"name": "other.txt", "tag_ids": [Command.clear()]})
        self.open_sub.group_ids = every
        self.open_sub.parent_id = self.shared.parent_id
        self.open_sub.parent_id = self.shared
        again = every.copy({"name": "The same people"})
        self.shared.group_ids = again
        self.assertTrue(dms_file.check_access_token(token))
        self.shared.group_ids = again | every
        self.assertTrue(dms_file.check_access_token(token))

    def test_a_token_with_a_zero_byte(self):
        for one in (self.shared, self.files[self.shared]):
            one.get_portal_url()
            self.assertFalse(one.check_access_token("a\0b"))

    def test_a_link_is_not_for_the_messages(self):
        public = self.env.ref("base.public_user")
        for one in (self.shared, self.files[self.shared]):
            token = token_of(one.get_portal_url())
            self.assertFalse(
                self.env[one._name]
                .with_user(public)
                ._get_thread_with_access(one.id, token=token)
            )


@tagged("post_install", "-at_install")
class TestLinkPage(HttpCase, LinkCase):
    def test_an_empty_file_downloads(self):
        dms_file = self.files[self.shared]
        dms_file.content = False
        token = token_of(dms_file.get_portal_url())
        response = self.url_open(
            f"/my/dms/file/{dms_file.id}/download?access_token={token}"
        )
        self.assertEqual((response.status_code, response.content), (200, b""))
        self.assertIn("Shared.txt", response.headers["Content-Disposition"])

    def test_a_portal_user_downloads_from_an_attachment_storage(self):
        """Also when the attachment is one of a record they cannot open."""
        portal = new_test_user(self.env, login="ln_portal", groups="base.group_portal")
        customer = self.env["dms.access.group"].create(
            {"name": "Customer", "explicit_user_ids": [Command.set(portal.ids)]}
        )
        model = self.env["ir.model"]._get("res.company")
        storage = self.env["dms.storage"].create(
            {
                "name": "Attachments",
                "save_type": "attachment",
                "model_ids": [Command.set(model.ids)],
            }
        )
        folder = self.Directory.create(
            {
                "name": "Conditions",
                "is_root_directory": True,
                "storage_id": storage.id,
                "model_id": model.id,
                "res_model": model.model,
                "res_id": self.env.company.id,
                "group_ids": [Command.set(customer.ids)],
            }
        )
        dms_file = self.File.create(
            {"name": "terms.txt", "directory_id": folder.id, "content": CONTENT}
        )
        self.assertTrue(dms_file.attachment_id)
        self.authenticate("ln_portal", "ln_portal")
        response = self.url_open(f"/my/dms/file/{dms_file.id}/download")
        self.assertEqual((response.status_code, response.content), (200, b"payslip"))

    def test_an_odd_token_is_the_normal_page(self):
        dms_file = self.files[self.shared]
        self.env.flush_all()
        for path in (
            f"/my/dms/directory/{self.shared.id}?access_token=",
            f"/my/dms/file/{dms_file.id}/download?access_token=",
        ):
            wrong, odd = self.url_open(path + "wrong"), self.url_open(path + "a%00b")
            pages = [(r.status_code, r.url.partition("?")[0]) for r in (odd, wrong)]
            self.assertEqual(*pages)

    def test_every_line_has_an_icon(self):
        """2026-12-24: a web link had a broken picture, and so had any other file
        dms knows no extension of."""
        folder = {"directory_id": self.shared.id}
        self.File.create(
            [
                {"name": "Prices", "pan_url": "https://example.com", **folder},
                {"name": "LICENSE", "content": False, **folder},
            ]
        )
        token = token_of(self.shared.get_portal_url())
        page = etree.HTML(
            self.url_open(
                f"/my/dms/directory/{self.shared.id}?access_token={token}"
            ).text
        )
        lines = {
            line.findtext(".//a/span[last()]"): line
            for line in page.iterfind(".//tbody/tr")
        }
        self.assertTrue({"Prices", "LICENSE", "Zopen sub"} <= set(lines))
        self.assertIsNotNone(lines.pop("Prices").find(".//i[@class]"))
        for name, line in lines.items():
            picture = self.url_open(line.find(".//img").get("src"))
            self.assertEqual(picture.status_code, 200, name)
            self.assertIn("image/", picture.headers["Content-Type"], name)

    def test_an_unknown_order(self):
        self.authenticate("ln_reader", "ln_reader")
        self.assertEqual(self.url_open("/my/dms?sortby=zzz").status_code, 200)

    def test_page_and_download(self):
        token = token_of(self.shared.get_portal_url())
        page = self.url_open(
            f"/my/dms/directory/{self.shared.id}?access_token={token}"
        ).text
        self.assertIn("Zopen sub", page)
        self.assertIn("Shared.txt", page)
        self.assertNotIn("Payroll secret", page)
        for folder, dms_file in self.files.items():
            response = self.url_open(
                f"/my/dms/file/{dms_file.id}/download?access_token={token}"
            )
            opens = folder in (self.shared, self.open_sub)
            self.assertEqual(response.content == b"payslip", opens, folder.name)
