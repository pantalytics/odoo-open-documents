# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64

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
