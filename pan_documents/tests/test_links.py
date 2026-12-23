# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
from urllib.parse import parse_qs, urlparse

from odoo.exceptions import UserError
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


@tagged("post_install", "-at_install")
class TestLinkPage(HttpCase, LinkCase):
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
