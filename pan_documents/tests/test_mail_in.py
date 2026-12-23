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
        msg = self.message(sender, files)
        return self.env["mail.thread"].message_process(None, msg.as_string())

    def message(self, sender, files):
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
        return msg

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

    def test_files_dms_would_refuse(self):
        """A mail whose file has a bad name or content still arrives."""
        files = [
            ("INV/1.pdf", b"x"),
            ("same.txt", b"1"),
            ("same.txt", b"2"),
            ("broken.png", bytes.fromhex("89504e470d0a1a0a00")),
            ("empty.csv", b""),
        ]
        # Not by message_process: on an error that waits for a lock of this test.
        parsed = self.env["mail.thread"].message_parse(
            self.message("scan@ours.example", files)
        )
        parsed["author_id"] = self.colleague.partner_id.id
        self.inbox._process_message(parsed)
        found = self.File.search([("directory_id", "=", self.inbox.id)])
        self.assertEqual(len(found), len(files), found.mapped("name"))

    def test_what_dms_does_not_take_stops_no_mail(self):
        params = self.env["ir.config_parameter"]
        params.set_param("dms.binary_max_size", 1)
        params.set_param("dms.forbidden_extensions", "exe")
        files = [
            ("film.mp4", b"x" * (1024 * 1024 + 1)),
            ("setup.exe", b"x"),
            ("small.txt", b"x"),
        ]
        parsed = self.env["mail.thread"].message_parse(
            self.message("scan@ours.example", files)
        )
        parsed["author_id"] = self.colleague.partner_id.id
        self.inbox._process_message(parsed)
        found = self.File.search([("directory_id", "=", self.inbox.id)])
        self.assertEqual(found.mapped("name"), ["small.txt"])
        # The mail itself keeps them all.
        self.assertEqual(len(parsed["attachments"]), 3)
        notes = " ".join(self.inbox.message_ids.mapped("body"))
        self.assertIn("Not in Documents: film.mp4", notes)
        self.assertIn("Not in Documents: setup.exe", notes)

    def test_the_same_mail_twice(self):
        files = [("once.txt", b"x")]
        self.mail("scan@ours.example", files)
        self.mail("scan@ours.example", files)
        found = self.File.search([("directory_id", "=", self.inbox.id)])
        self.assertEqual(found.mapped("name"), ["once.txt"])

    def test_a_mail_without_a_file(self):
        self.mail("scan@ours.example", [])
        self.assertFalse(self.File.search([("directory_id", "=", self.inbox.id)]))
