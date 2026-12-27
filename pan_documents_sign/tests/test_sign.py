# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import io

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools.pdf import PdfFileWriter


@tagged("post_install", "-at_install")
class TestSign(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        writer = PdfFileWriter()
        writer.addBlankPage(width=595, height=842)
        with io.BytesIO() as buffer:
            writer.write(buffer)
            cls.pdf = buffer.getvalue()
        cls.folder = cls.env["dms.directory"].create(
            {
                "name": "Contracts",
                "parent_id": cls.env["dms.directory"]
                .search([("pan_role", "=", "company")])
                .id,
            }
        )
        cls.partner = cls.env["res.partner"].create(
            {"name": "Signer", "email": "signer@example.com"}
        )
        cls.tag = cls.env["dms.tag"].create({"name": "Contract"})
        cls.file = cls.env["dms.file"].create(
            {
                "name": "lease.pdf",
                "directory_id": cls.folder.id,
                "content": base64.b64encode(cls.pdf),
                "pan_partner_id": cls.partner.id,
                "tag_ids": cls.tag.ids,
            }
        )
        cls.sender = new_test_user(
            cls.env,
            login="sender",
            groups="base.group_user,dms.group_dms_user,sign_oca.sign_oca_group_user",
        )

    def test_signed_copy_is_in_the_folder(self):
        action = self.file.with_user(self.sender).action_pan_request_signature()
        wizard = (
            self.env["pan.sign.send"].with_user(self.sender).browse(action["res_id"])
        )
        self.assertEqual(wizard.signer_ids.partner_id, self.partner)
        self.assertEqual(wizard.name, "lease")
        wizard.action_send()
        request = self.env["sign.oca.request"].search(
            [("record_ref", "=", f"dms.file,{self.file.id}")]
        )
        self.assertEqual(len(request), 1)
        request.signer_ids.signed_on = "2026-01-01"
        request.state = "2_signed"
        request._pan_finalize()
        signed = self.folder.file_ids - self.file
        self.assertEqual(signed.name, "lease (signed).pdf")
        self.assertEqual(signed.tag_ids, self.tag)
        self.assertEqual(
            base64.b64decode(signed.content), request.pan_signed_attachment_id.raw
        )
        request._pan_finalize()
        self.assertEqual(len(self.folder.file_ids), 2)

    def test_the_folder_is_in_the_trash_by_then(self):
        """Signing goes on; the copy is with the file and in no list."""
        action = self.file.with_user(self.sender).action_pan_request_signature()
        self.env["pan.sign.send"].browse(action["res_id"]).action_send()
        request = self.env["sign.oca.request"].search(
            [("record_ref", "=", f"dms.file,{self.file.id}")]
        )
        self.folder.action_pan_trash()
        request.signer_ids.signed_on = "2026-01-01"
        request.state = "2_signed"
        request._pan_finalize()
        everything = self.env["dms.file"].with_context(active_test=False)
        inside = everything.search([("directory_id", "=", self.folder.id)])
        self.assertEqual(inside, self.file)
        self.assertEqual(
            self.file.message_ids.attachment_ids.mapped("name"), ["lease (signed).pdf"]
        )

    def test_one_pdf(self):
        text = self.env["dms.file"].create(
            {
                "name": "a.txt",
                "directory_id": self.folder.id,
                "content": base64.b64encode(b"text"),
            }
        )
        with self.assertRaises(UserError):
            text.action_pan_request_signature()
        with self.assertRaises(UserError):
            (self.file | text).action_pan_request_signature()
