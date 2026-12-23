# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
from urllib.parse import parse_qs, urlparse

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import HttpCase, new_test_user, tagged

from .common import DocumentsCase

CONTENT = base64.b64encode(b"payslip")


def token_of(url):
    return parse_qs(urlparse(url).query)["access_token"][0]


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
        token = token_of(self.shared.with_user(self.reader).get_portal_url())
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
