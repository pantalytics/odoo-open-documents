# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
from email.message import EmailMessage

from .common import DocumentsCase


class TestMailIn(DocumentsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        domain = cls.env.company.alias_domain_id
        if not domain:
            domain = cls.env["mail.alias.domain"].create({"name": "example.com"})
            cls.env.company.alias_domain_id = domain
        cls.inbox = cls.env["dms.directory"].search([("pan_role", "=", "inbox")])
        cls.inbox.alias_id.alias_domain_id = domain
        cls.sender = cls.env["res.partner"].create(
            {"name": "Supplier Billing", "email": "billing@supplier.example"}
        )

    def mail(self, sender, files):
        msg = EmailMessage()
        msg["From"] = sender
        msg["To"] = self.inbox.alias_email
        msg["Subject"] = "Invoice"
        msg["Message-Id"] = f"<{id(files)}.pan-documents@supplier.example>"
        msg.set_content("Invoice attached.")
        for name, content in files:
            msg.add_attachment(
                content, maintype="application", subtype="octet-stream", filename=name
            )
        return self.env["mail.thread"].message_process(None, msg.as_string())

    def test_address(self):
        self.assertTrue(self.inbox.alias_email.startswith("documents@"))

    def test_each_attachment_becomes_a_file_in_inbox(self):
        self.mail(
            "Supplier Billing <billing@supplier.example>",
            [("invoice.pdf", b"%PDF-1.4 invoice"), ("terms.txt", b"terms")],
        )
        files = self.File.search([("directory_id", "=", self.inbox.id)])
        self.assertEqual(set(files.mapped("name")), {"invoice.pdf", "terms.txt"})
        invoice = files.filtered(lambda f: f.name == "invoice.pdf")
        self.assertEqual(base64.b64decode(invoice.content), b"%PDF-1.4 invoice")

    def test_unknown_sender_is_refused(self):
        self.mail("stranger@spam.example", [("x.exe.txt", b"x")])
        self.assertFalse(self.File.search([("directory_id", "=", self.inbox.id)]))
