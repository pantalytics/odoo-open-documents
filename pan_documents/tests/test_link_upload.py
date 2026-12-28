# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""What the link opens: nothing, a look, or adding files. And its password."""

import base64
import re
from datetime import timedelta

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import HttpCase, tagged

from .test_share import CONTENT, ShareCase


@tagged("post_install", "-at_install")
class LinkUploadCase(ShareCase, HttpCase):
    def general(self, target, by=None, **values):
        self.env.flush_all()
        target.with_user(by or self.editor)._pan_set_general(**values)
        self.env.flush_all()
        self.env.invalidate_all()
        return target.access_token

    def csrf(self, page):
        return re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)

    def path(self, folder, key=None):
        return f"/my/dms/directory/{folder.id}" + (
            f"?access_token={key}" if key else ""
        )

    def send(self, folder, files, key=None, csrf=None):
        self.env.flush_all()
        csrf = csrf or self.csrf(self.url_open("/web/login"))
        data = {"csrf_token": csrf}
        if key:
            data["access_token"] = key
        return self.url_open(
            f"/my/dms/directory/{folder.id}/upload",
            data=data,
            files=[("ufile", (name, content)) for name, content in files],
        )

    def names(self, folder):
        self.env.invalidate_all()
        return sorted(folder.file_ids.mapped("name"))


class TestUploadByLink(LinkUploadCase):
    def test_a_visitor_adds_files(self):
        self.top.pan_owner_id = self.manager
        key = self.general(self.top, link=True, upload=True)
        page = self.url_open(self.path(self.top, key))
        self.assertIn("o_pan_upload", page.text)
        done = self.send(self.top, [("Team.txt", b"two"), ("../a/b.txt", b"b")], key)
        self.assertEqual(done.status_code, 200)
        self.assertIn("Files added", done.text)
        self.assertEqual(len(self.names(self.top)), 3)
        self.assertEqual(self.file.content, CONTENT)
        added = self.top.file_ids - self.file
        self.assertIn("Team(1).txt", added.mapped("name"))
        self.assertFalse([name for name in added.mapped("name") if "/" in name])
        self.assertEqual(added.pan_owner_id, self.editor)
        self.assertEqual(added.mapped("pan_by_link"), [True, True])
        self.assertFalse(added.pan_partner_id)
        self.assertIn("the link", self.top.message_ids[:1].body)
        self.assertNotIn("Files added", self.url_open(self.path(self.top, key)).text)
        # Below it too, not in a folder with groups of its own.
        self.send(self.sub, [("sub.txt", b"s")], key)
        self.assertIn("sub.txt", self.names(self.sub))
        self.send(self.secret, [("no.txt", b"s")], key)
        self.assertEqual(self.names(self.secret), ["Secret.txt"])

    def test_with_two_companies_it_is_seen_in_the_folder(self):
        self.env["res.company"].create({"name": "Second Company"})
        self.assertFalse(self.top.pan_company_id)
        key = self.general(self.top, link=True, upload=True)
        done = self.send(self.top, [("seen.txt", b"s")], key)
        self.assertIn("seen.txt</", done.text.replace("\n", "").replace(" ", ""))
        self.top.pan_company_id = self.env.company  # ends the link
        key = self.general(self.top, link=True, upload=True)
        done = self.send(self.top, [("again.txt", b"s")], key)
        self.assertIn("again.txt</", done.text.replace("\n", "").replace(" ", ""))

    def test_who_may_not(self):
        view = self.general(self.top, link=True)
        self.assertNotIn("o_pan_upload", self.url_open(self.path(self.top, view)).text)
        for key in (view, None, "wrong", "a\0b"):
            self.send(self.top, [("no.txt", b"n")], key)
        file_key = self.general(self.file, link=True)
        self.send(self.top, [("no.txt", b"n")], file_key)
        self.assertEqual(self.names(self.top), ["Team.txt"])
        got = self.url_open(
            f"/my/dms/directory/{self.top.id}/upload",
            data={"access_token": view},
            files=[("ufile", ("no.txt", b"n"))],
        )
        self.assertEqual(got.status_code, 400)  # no csrf token

    def test_it_ends_with_the_link(self):
        key = self.general(self.top, link=True, upload=True)
        self.top.pan_link_until = fields.Date.today() - timedelta(days=1)
        self.send(self.top, [("late.txt", b"n")], key)
        self.top.pan_link_until = False
        self.top.with_user(self.editor).action_pan_stop_sharing()
        self.assertFalse(self.top.pan_link_upload)
        self.send(self.top, [("late.txt", b"n")], key)
        self.assertEqual(self.names(self.top), ["Team.txt"])
        # A link made again does not take files because the one before did.
        self.top.with_user(self.editor).get_portal_url()
        self.assertFalse(self.top.pan_link_upload)

    def test_limits(self):
        key = self.general(self.top, link=True, upload=True)
        params = self.env["ir.config_parameter"].sudo()
        params.set_param("dms.binary_max_size", "1")
        params.set_param("dms.forbidden_extensions", "exe")
        done = self.send(
            self.top, [("big.txt", b"x" * (1024 * 1024 + 1)), ("ok.txt", b"x")], key
        )
        self.assertIn("big.txt: larger than 1 MB", done.text)
        self.assertEqual(self.names(self.top), ["Team.txt", "ok.txt"])
        done = self.send(self.top, [("bad.exe", b"MZ")], key)
        self.assertIn("bad.exe: this type of file is not allowed", done.text)
        params.set_param("pan_documents.uploads_a_day", "3")
        done = self.send(self.top, [(f"{n}.txt", b"x") for n in range(5)], key)
        self.assertIn("too many files", done.text)
        self.assertEqual(len(self.top.file_ids), 4)
        self.assertEqual(self.top.sudo().pan_uploads, 3)  # not what was refused
        self.top.file_ids[-1:].unlink()  # makes no room
        self.assertIn(
            "too many files", self.send(self.top, [("m.txt", b"x")], key).text
        )
        with freeze_time(fields.Datetime.now() + timedelta(days=1, minutes=1)):
            self.assertEqual(self.top._pan_upload_room(), 3)
        params.set_param("pan_documents.uploads_a_day", "many")
        self.send(self.top, [(f"n{n}.txt", b"x") for n in range(25)], key)
        self.assertEqual(len(self.top.file_ids), 23)

    def test_a_portal_editor(self):
        self.share(self.sub, self.portal, "edit", by=self.editor)
        self.authenticate("sh_portal", "sh_portal")
        self.assertIn("o_pan_upload", self.url_open(self.path(self.sub)).text)
        self.send(self.sub, [("mine.txt", b"m")])
        added = self.sub.file_ids - self.files[self.sub]
        self.assertEqual(added.name, "mine.txt")
        self.assertEqual(added.pan_partner_id, self.portal.partner_id)
        self.assertEqual(added.pan_owner_id, self.editor)
        self.send(self.top, [("no.txt", b"n")])
        self.assertEqual(self.names(self.top), ["Team.txt"])
        self.sub.pan_access_ids.role = "view"
        self.send(self.sub, [("no.txt", b"n")])
        self.sub.pan_access_ids.role = "edit"
        self.sub.pan_access_ids.expiration_date = "2020-01-01"
        self.send(self.sub, [("no.txt", b"n")])
        self.assertEqual(self.names(self.sub), ["Sub.txt", "mine.txt"])

    def test_a_contact_without_a_login(self):
        row = self.share(self.sub, self.guest, "edit")
        self.send(self.sub, [("mine.txt", b"m")], row.access_token)
        added = self.sub.file_ids - self.files[self.sub]
        self.assertEqual(added.pan_partner_id, self.guest)
        row.role = "view"
        self.send(self.sub, [("no.txt", b"m")], row.access_token)
        self.assertEqual(len(self.sub.file_ids), 2)

    def test_who_gives_it(self):
        self.top.pan_owner_id = self.viewer
        for user in (self.viewer, self.other, self.portal):
            with self.assertRaises(AccessError):
                self.general(self.top, by=user, link=True, upload=True)
        self.general(self.top, by=self.viewer, link=True)
        with self.assertRaises(AccessError):
            self.top.with_user(self.editor).write({"pan_link_upload": True})

    def test_tags_and_an_activity(self):
        tag = self.env["dms.tag"].create({"name": "New"})
        self.top.write(
            {
                "pan_arrival_tag_ids": [Command.set(tag.ids)],
                "pan_arrival_activity_type_id": self.env.ref(
                    "mail.mail_activity_data_todo"
                ).id,
                "pan_arrival_user_id": self.viewer.id,
                "pan_arrival_days": 2,
            }
        )
        key = self.general(self.top, link=True, upload=True)
        self.send(self.top, [("n.txt", b"x")], key)
        added = self.top.file_ids - self.file
        self.assertEqual(added.tag_ids, tag)
        self.assertEqual(added.activity_ids.user_id, self.viewer)
        self.assertEqual(
            added.activity_ids.date_deadline, fields.Date.today() + timedelta(days=2)
        )
        self.assertFalse(self.file.activity_ids)


class TestLinkPassword(LinkUploadCase):
    def unlock(self, key, password):
        self.env.flush_all()
        page = self.url_open("/web/login")
        return self.url_open(
            "/my/dms/unlock",
            data={
                "csrf_token": self.csrf(page),
                "access_token": key,
                "password": password,
            },
        )

    def test_it_is_asked_and_opens(self):
        key = self.general(self.top, link=True, upload=True, password="s3cret")
        self.assertNotIn("s3cret", self.top.pan_link_password)
        download = f"/my/dms/file/{self.file.id}/download?access_token={key}"
        content = f"/web/content/dms.file/{self.file.id}/content?access_token={key}"
        for path in (self.path(self.top, key), download):
            page = self.url_open(path)
            self.assertIn('name="password"', page.text)
            self.assertNotIn("Team", page.text)
        self.assertEqual(self.url_open(content).status_code, 404)
        self.send(self.top, [("no.txt", b"n")], key)
        self.assertEqual(self.names(self.top), ["Team.txt"])
        self.assertIn("Wrong password", self.unlock(key, "guess").text)
        self.assertNotEqual(self.url_open(download).content, b"plan")

        self.assertIn("Team.txt", self.unlock(key, "s3cret").text)
        self.assertEqual(self.url_open(download).content, b"plan")
        # Another password asks again, and so does a visitor of their own.
        self.general(self.top, password="other")
        self.assertNotEqual(self.url_open(download).content, b"plan")
        self.unlock(key, "other")
        self.assertEqual(self.url_open(download).content, b"plan")
        self.opener.cookies.clear()
        self.assertNotEqual(self.url_open(download).content, b"plan")
        self.general(self.top, password=False)
        self.assertEqual(self.url_open(download).content, b"plan")

    def test_a_file(self):
        key = self.general(self.file, link=True, password="s3cret")
        download = f"/my/dms/file/{self.file.id}/download?access_token={key}"
        self.assertNotEqual(self.url_open(download).content, b"plan")
        self.assertEqual(self.unlock(key, "s3cret").content, b"plan")

    def test_tries_are_limited(self):
        key = self.general(self.file, link=True, password="s3cret")
        for _try in range(10):
            self.unlock(key, "guess")
            self.opener.cookies.clear()
        self.assertNotEqual(self.unlock(key, "s3cret").content, b"plan")
        self.env.invalidate_all()
        self.file.pan_link_tried_at = fields.Datetime.now() - timedelta(minutes=16)
        self.assertEqual(self.unlock(key, "s3cret").content, b"plan")

    def test_an_unknown_link(self):
        for key in ("wrong", "", "a\0b"):
            got = self.unlock(key, "x")
            self.assertEqual(got.status_code, 404)
            self.assertIn("This link has ended.", got.text)

    def test_a_personal_link_asks_nothing(self):
        self.general(self.file, link=True, password="s3cret")
        row = self.share(self.file, self.guest)
        got = self.url_open(
            f"/my/dms/file/{self.file.id}/download?access_token={row.access_token}"
        )
        self.assertEqual(got.content, base64.b64decode(CONTENT))
