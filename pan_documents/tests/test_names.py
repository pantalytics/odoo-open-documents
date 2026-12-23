# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Files that come with a name nobody chose here, and content that is broken."""

import base64
from unittest.mock import patch

from odoo.exceptions import ValidationError
from odoo.http import Request
from odoo.tests import HttpCase, new_test_user, tagged

from .common import DocumentsCase

BROKEN_PNG = bytes.fromhex("89504e470d0a1a0a00")


class TestNames(DocumentsCase):
    def setUp(self):
        super().setUp()
        self.partner = self.company()

    def post(self, *names, content=b"x"):
        for name in names:
            self.partner.message_post(body="x", attachments=[(name, content)])

    def names(self):
        folder = self.folder_of(self.partner)
        self.assertEqual(len(folder), 1)
        return sorted(folder.file_ids.mapped("name"))

    def test_two_messages_with_the_same_picture(self):
        self.post("image.png", "image.png", "image.png")
        self.assertEqual(self.names(), ["image(1).png", "image(2).png", "image.png"])

    def test_the_same_name_twice_in_one_message(self):
        self.partner.message_post(
            body="x", attachments=[("scan.pdf", b"1"), ("scan.pdf", b"2")]
        )
        self.assertEqual(self.names(), ["scan(1).pdf", "scan.pdf"])

    def test_names_dms_refuses(self):
        self.post("INV/2026/0001.pdf", "..", "x" * 300 + ".pdf")
        names = self.names()
        self.assertIn("INV-2026-0001.pdf", names)
        self.assertIn("file", names)
        long = [name for name in names if name.startswith("xxx")]
        self.assertTrue(long[0].endswith("x.pdf"))
        self.assertLessEqual(len(long[0]), 200)

    def test_the_attachment_keeps_its_name(self):
        self.post("INV/2026/0001.pdf")
        attachment = self.folder_of(self.partner).file_ids.attachment_id
        self.assertEqual(attachment.name, "INV/2026/0001.pdf")

    def test_a_picture_odoo_cannot_read(self):
        self.post("broken.png", content=BROKEN_PNG)
        dms_file = self.folder_of(self.partner).file_ids
        self.assertEqual(base64.b64decode(dms_file.content), BROKEN_PNG)
        self.assertFalse(dms_file.image_1920)

    def test_someone_without_the_folder_makes_no_second_one(self):
        """dms makes a folder when the user finds none."""
        self.post("a.txt")
        folder = self.folder_of(self.partner)
        customer = self.user("nm_customer", "base.group_portal")
        Attachment = self.env["ir.attachment"].with_user(customer)
        found = Attachment._get_dms_directories("res.partner", self.partner.id)
        self.assertEqual(found, folder)

    def test_a_chosen_name_is_still_refused(self):
        inbox = self.folder("inbox")
        values = {"name": "a.txt", "directory_id": inbox.id, "content": b"eA=="}
        self.File.create(values)
        with self.assertRaises(ValidationError):
            self.File.create(values)

    def test_a_restored_file_next_to_a_newer_one(self):
        values = {
            "name": "price.txt",
            "directory_id": self.folder("inbox").id,
            "content": b"eA==",
        }
        old = self.File.create(values)
        old.action_archive()
        self.env.invalidate_all()
        new = self.File.create(values)
        old.action_unarchive()
        self.assertEqual((old.name, new.name), ("price(1).txt", "price.txt"))

    def test_very_many_files_at_once(self):
        inbox, purchases = self.folder("inbox"), self.folder("purchases")
        values = {"directory_id": inbox.id, "content": b"eA=="}
        files = self.File.create([dict(values, name=f"{n}.txt") for n in range(5)])
        many = "odoo.addons.pan_documents.models.dms_file.PREFETCH_MAX"
        with patch("odoo.orm.models.PREFETCH_MAX", 2), patch(many, 2):
            files.mapped("directory_id")
            files.write({"directory_id": purchases.id})
        self.assertEqual(files.directory_id, purchases)

    def test_access_group_fields(self):
        fields_ = self.env["dms.access.group"]._fields
        for name in ("directory_ids", "complete_directory_ids", "users"):
            self.assertFalse(fields_[name].bypass_search_access, name)


@tagged("post_install", "-at_install")
class TestUpload(HttpCase, DocumentsCase):
    def test_a_second_scan_is_numbered(self):
        new_test_user(self.env, login="up_user", groups="dms.group_dms_user")
        self.authenticate("up_user", "up_user")
        inbox = self.folder("inbox")
        for _ in range(2):
            answer = self.url_open(
                "/web/binary/upload_dms_file",
                data={
                    "directory_id": inbox.id,
                    "csrf_token": Request.csrf_token(self),
                },
                files=[("ufile", ("scan.pdf", b"x", "application/pdf"))],
            ).json()
            self.assertNotIn("error", answer[0])
        names = inbox.file_ids.mapped("name")
        self.assertEqual(sorted(names), ["scan(1).pdf", "scan.pdf"])
