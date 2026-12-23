# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import uuid
from email.message import EmailMessage

from odoo.tests import new_test_user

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
        cls.colleague = new_test_user(
            cls.env,
            login="scanner",
            groups="base.group_user",
            email="scan@ours.example",
        )
        cls.env["res.partner"].create(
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
            "Scanner <scan@ours.example>",
            [("invoice.pdf", b"%PDF-1.4 invoice"), ("terms.txt", b"terms")],
        )
        files = self.File.search([("directory_id", "=", self.inbox.id)])
        self.assertEqual(set(files.mapped("name")), {"invoice.pdf", "terms.txt"})
        invoice = files.filtered(lambda f: f.name == "invoice.pdf")
        self.assertEqual(base64.b64decode(invoice.content), b"%PDF-1.4 invoice")

    def test_a_stored_contact_is_refused(self):
        # Every customer is a stored contact, and From can be forged.
        self.mail("billing@supplier.example", [("x.txt", b"x")])
        self.assertFalse(self.File.search([("directory_id", "=", self.inbox.id)]))

    def answer(self, sender, files, folder):
        """An answer to a message of the folder does not pass the address."""
        parent = folder.message_post(body="Received", message_type="comment")
        msg = EmailMessage()
        msg["From"] = sender
        msg["To"] = "someone@elsewhere.example"
        msg["Subject"] = "Re: Invoice"
        msg["Message-Id"] = f"<{uuid.uuid4()}@supplier.example>"
        msg["In-Reply-To"] = msg["References"] = parent.message_id
        msg.set_content("Answer.")
        for name, content in files:
            msg.add_attachment(
                content, maintype="application", subtype="octet-stream", filename=name
            )
        self.env["mail.thread"].message_process(None, msg.as_string())
        return self.File.search([("directory_id", "=", folder.id)]).mapped("name")

    def test_an_answer_of_a_contact_adds_no_file(self):
        purchases = self.folder("purchases")
        for folder in (self.inbox, purchases):
            files = [("reply.txt", b"x")]
            self.assertFalse(self.answer("billing@supplier.example", files, folder))
            self.assertEqual(
                self.answer("scan@ours.example", files, folder), ["reply.txt"]
            )

    def test_an_answer_to_an_address_for_everyone(self):
        purchases = self.folder("purchases")
        purchases.write({"alias_name": "bills", "alias_contact": "everyone"})
        files = [("bill.txt", b"x")]
        self.assertEqual(
            self.answer("billing@supplier.example", files, purchases), ["bill.txt"]
        )

    def test_unknown_sender_is_refused(self):
        self.mail("stranger@spam.example", [("x.exe.txt", b"x")])
        self.assertFalse(self.File.search([("directory_id", "=", self.inbox.id)]))
