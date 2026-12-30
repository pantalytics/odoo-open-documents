# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
from unittest.mock import patch

from .common import DocumentsCase

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGA"
    "WjR9awAAAABJRU5ErkJggg=="
)


class TestAttachments(DocumentsCase):
    def assertFiledOnce(self, record, name, content):
        record.message_post(body="See attached", attachments=[(name, content)])
        attachment = self.env["ir.attachment"].search(
            [
                ("res_model", "=", record._name),
                ("res_id", "=", record.id),
                ("name", "=", name),
            ]
        )
        self.assertEqual(len(attachment), 1)
        dms_file = self.File.search([("attachment_id", "=", attachment.id)])
        self.assertEqual(len(dms_file), 1)
        self.assertEqual(dms_file.directory_id, self.folder_of(record))
        self.assertEqual(dms_file.name, name)
        self.assertEqual(base64.b64decode(dms_file.content), content)
        # Linked, not copied: the file's content is the attachment's.
        self.assertFalse(dms_file.content_binary)
        self.assertEqual(dms_file.size, len(content))
        self.assertEqual(
            self.env["ir.attachment"].search_count(
                [("checksum", "=", attachment.checksum)]
            ),
            1,
        )
        return dms_file

    def test_partner_chatter(self):
        self.assertFiledOnce(self.company(), "offer.pdf", b"%PDF-1.4 offer")

    def test_project_chatter(self):
        self.assertFiledOnce(self.project(), "plan.txt", b"the plan")

    def test_sale_order_chatter(self):
        self.assertFiledOnce(self.order(), "signed.txt", b"signed order")

    def test_the_signed_report_of_a_work_order(self):
        """2026-12-24: it was on the order and nowhere in Documents."""
        order = self.work_order()
        self.assertFalse(self.folder_of(order), "no folder without a file")
        report = self.assertFiledOnce(order, "Work order.pdf", b"%PDF-1.4 signed")
        folder = report.directory_id
        self.assertEqual(folder.parent_id, self.folder("work_orders"))
        self.assertEqual(folder.name, order.display_name)

    def test_new_content_is_written_by_the_user(self):
        """The app of the record may refuse it, and it lets the superuser."""
        user = self.user("docs_writer", "base.group_user,dms.group_dms_user")
        user.group_ids += self.env.ref("base.group_partner_manager")
        dms_file = self.assertFiledOnce(self.company(), "signed.txt", b"signed")
        Attachment = type(self.env["ir.attachment"])
        write = Attachment.write
        writers = []

        def note_writer(attachments, vals):
            if attachments == dms_file.attachment_id:
                writers.append((attachments.env.uid, attachments.env.su))
            return write(attachments, vals)

        with patch.object(Attachment, "write", note_writer):
            mine = dms_file.with_user(user)
            mine.content = base64.b64encode(b"other")
            self.env.flush_all()
        self.assertEqual(writers, [(user.id, False)])
        self.assertEqual(dms_file.attachment_id.raw, b"other")

    def test_deleting_the_file_deletes_the_attachment(self):
        partner = self.company()
        dms_file = self.assertFiledOnce(partner, "old.txt", b"old")
        attachment = dms_file.attachment_id
        dms_file.unlink()
        self.assertFalse(attachment.exists())

    def test_a_logo_is_not_a_document(self):
        partner = self.company()
        partner.image_1920 = base64.b64encode(PNG)
        self.assertFalse(
            self.File.search([("directory_id", "=", self.folder_of(partner).id)])
        )
