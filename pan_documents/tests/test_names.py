# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Files that come with a name nobody chose here, and content that is broken."""

import base64
from unittest.mock import patch

from odoo.exceptions import ValidationError
from odoo.http import Request
from odoo.tests import HttpCase, new_test_user, tagged

from ..models.dms_file import numbered_name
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

    def test_a_long_name_with_a_number(self):
        self.assertEqual(numbered_name("a.txt", {"a.txt"}), "a(1).txt")
        for name in ("n" * 251 + ".txt", "é" * 125 + "1.txt", "x." + "y" * 253):
            self.assertEqual(len(name.encode()), 255)
            taken = {name}
            for _ in range(12):
                free = numbered_name(name, taken)
                self.assertNotIn(free, taken)
                self.assertLessEqual(len(free.encode()), 255)
                taken.add(free)
            self.assertTrue(name.endswith(".txt") == free.endswith("(12).txt"))

    def test_a_copied_folder_with_numbered_files(self):
        top = self.folder("purchases")
        folder = self.Directory.create({"name": "Scans", "parent_id": top.id})
        for name in ("scan.pdf", "scan(1).pdf", "n" * 251 + ".pdf"):
            values = {"name": name, "directory_id": folder.id, "content": "eA=="}
            self.File.create(values)
        self.assertEqual(len(folder.copy().file_ids), 3)

    def test_a_copied_folder_keeps_the_names_in_it(self):
        """A folder with the forms for a new project is copied for each."""
        top = self.folder("purchases")
        folder = self.Directory.create({"name": "Forms", "parent_id": top.id})
        below = self.Directory.create({"name": "Drawings", "parent_id": folder.id})
        for name, where in (
            ("quote.txt", folder),
            ("quote(1).txt", folder),
            ("plan.txt", below),
        ):
            values = {"name": name, "directory_id": where.id, "content": "eA=="}
            self.File.create(values)
        copied = folder.copy()
        self.assertEqual(copied.name, "Forms(1)")
        self.assertEqual(
            sorted(copied.file_ids.mapped("name")), ["quote(1).txt", "quote.txt"]
        )
        self.assertEqual(copied.child_directory_ids.name, "Drawings")
        self.assertEqual(copied.child_directory_ids.file_ids.name, "plan.txt")

    def test_two_of_one_name_restored_together(self):
        folder = self.folder("purchases")
        values = {"name": "a.txt", "directory_id": folder.id, "content": "eA=="}
        old = self.File
        for _ in range(2):
            old |= self.File.create(values)
            old.action_archive()
            self.env.invalidate_all()
        old.action_unarchive()
        self.assertEqual(sorted(old.mapped("name")), ["a(1).txt", "a.txt"])

    def test_a_name_that_is_taken_is_said(self):
        """Of many files that are moved, one can be the reason."""
        inbox, purchases = self.folder("inbox"), self.folder("purchases")
        values = {"directory_id": inbox.id, "content": b"eA=="}
        files = self.File.create([dict(values, name=f"{n}.txt") for n in range(5)])
        self.File.create(dict(values, name="3.txt", directory_id=purchases.id))
        with self.assertRaisesRegex(ValidationError, r"3\.txt"):
            files.write({"directory_id": purchases.id})

    def test_restored_with_the_longest_name(self):
        name = "n" * 251 + ".txt"
        folder = self.folder("purchases")
        values = {"name": name, "directory_id": folder.id, "content": "eA=="}
        old = self.File.create(values)
        old.action_archive()
        self.env.invalidate_all()
        self.File.create(values)
        old.action_unarchive()
        self.assertTrue(old.name.endswith("n(1).txt"))

    def left_out(self):
        notes = " ".join(self.partner.message_ids.mapped("body"))
        return notes.count("Not in Documents:"), notes

    def test_what_dms_does_not_take_stops_no_message(self):
        params = self.env["ir.config_parameter"]
        params.set_param("dms.binary_max_size", 1)
        params.set_param("dms.forbidden_extensions", "exe, bat")
        message = self.partner.message_post(
            body="Look",
            attachments=[
                ("film.mp4", b"x" * (1024 * 1024 + 1)),
                ("SETUP.EXE", b"x"),
                ("small.txt", b"x"),
            ],
        )
        self.assertEqual(len(message.attachment_ids), 3)
        self.assertEqual(self.names(), ["small.txt"])
        count, notes = self.left_out()
        self.assertEqual(count, 2)
        self.assertIn("film.mp4", notes)
        self.assertIn("SETUP.EXE", notes)
        # Nor does it stop the Documents button.
        self.partner.action_pan_documents()
        self.assertEqual(self.names(), ["small.txt"])

    def test_an_attachment_from_the_composer(self):
        self.env["ir.config_parameter"].set_param("dms.forbidden_extensions", "exe")
        attachment = self.env["ir.attachment"].create(
            {
                "name": "setup.exe",
                "raw": b"x",
                "res_model": "mail.compose.message",
                "res_id": 0,
            }
        )
        message = self.partner.message_post(body="x", attachment_ids=attachment.ids)
        self.assertEqual(message.attachment_ids, attachment)
        self.assertEqual(attachment.res_id, self.partner.id)
        self.assertEqual(self.left_out()[0], 1)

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
