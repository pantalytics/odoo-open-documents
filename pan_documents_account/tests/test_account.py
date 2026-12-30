# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import re

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, new_test_user, tagged

from ..hooks import uninstall_hook

INTERNAL = "base.group_user,dms.group_dms_user"


@tagged("post_install", "-at_install")
class TestAccount(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids |= cls.env.ref("dms.group_dms_manager")
        cls.File = cls.env["dms.file"].sudo()
        cls.app = cls.env["pan.documents.app"].search(
            [("model", "=", "account.journal")]
        )
        cls.app.enabled = True
        cls.journal = cls.company_data["default_journal_purchase"]
        cls.bill = cls.init_invoice("in_invoice", amounts=[100])
        cls.biller = cls.new_user("biller", "account.group_account_invoice")
        cls.reader = cls.new_user("bookkeeper", "account.group_account_readonly")
        cls.clerk = cls.new_user("clerk")
        cls.company_folder = cls.env["dms.directory"].search(
            [("pan_role", "=", "company")]
        )

    @classmethod
    def new_user(cls, login, groups=""):
        return new_test_user(
            cls.env,
            login=login,
            groups=",".join(filter(None, [INTERNAL, groups])),
            company_id=cls.env.company.id,
            company_ids=[(6, 0, cls.env.company.ids)],
        )

    def attach(self, record, name="bill.pdf", **values):
        return self.env["ir.attachment"].create(
            {"name": name, "raw": b"x", "res_model": record._name, "res_id": record.id}
            | values
        )

    def file_of(self, attachment):
        return self.File.search([("attachment_id", "=", attachment.id)])

    def assert_folder_of(self, folder, journal):
        """Another company has journals of the same name: then the folder gets a number."""
        self.assertEqual(
            (folder.res_model, folder.res_id), ("account.journal", journal.id)
        )
        self.assertRegex(folder.name, rf"^{re.escape(journal.name)}(\(\d+\))?$")

    def own_file(self, name="scan.pdf", content=b"%PDF-1.4", **values):
        return self.env["dms.file"].create(
            dict(
                values,
                name=name,
                directory_id=self.company_folder.id,
                content=base64.b64encode(content),
            )
        )

    def test_folder_per_journal(self):
        dms_file = self.file_of(self.attach(self.bill))
        folder = dms_file.directory_id
        self.assert_folder_of(folder, self.journal)
        self.assertEqual(folder.parent_id, self.app.directory_id)
        self.assertEqual(folder.parent_id.name, "Finance")
        self.assertEqual(dms_file.pan_record_ref, self.bill)

    def test_who_reads_the_bill_reads_the_file(self):
        dms_file = self.file_of(self.attach(self.bill, "secret bill.pdf"))
        for user in (self.biller, self.reader):
            self.assertTrue(dms_file.with_user(user).has_access("read"))
        found = self.env["dms.file"].with_user(self.clerk)
        self.assertFalse(found.search([("name", "=", "secret bill.pdf")]))
        with self.assertRaises(AccessError):
            dms_file.with_user(self.clerk).read(["name"])
        self.assertTrue(dms_file.with_user(self.biller).has_access("write"))
        self.assertFalse(dms_file.with_user(self.reader).has_access("write"))

    def test_salesperson_sees_no_bill(self):
        if "sale.order" not in self.env:
            self.skipTest("pan_documents: Sales is not installed")
        seller = self.new_user("seller", "sales_team.group_sale_salesman_all_leads")
        bill_file = self.file_of(self.attach(self.bill, "secret bill.pdf"))
        journal_file = self.file_of(self.attach(self.journal, "bank mandate.pdf"))
        found = self.env["dms.file"].with_user(seller).search([])
        self.assertNotIn(bill_file, found.sudo())
        self.assertNotIn(journal_file, found.sudo())
        self.assertFalse(bill_file.with_user(seller).has_access("read"))

    def test_sent_invoice(self):
        invoice = self.init_invoice("out_invoice", amounts=[100], post=True)
        sent = self.attach(invoice, "INV.pdf", res_field="invoice_pdf_report_file")
        self.assertTrue(self.file_of(sent))
        other = self.attach(invoice, "x.pdf", res_field="something_else")
        self.assertFalse(self.file_of(other))

    def test_journal_settings(self):
        tag = self.env["dms.tag"].create({"name": "Bills"})
        self.journal.pan_document_tag_ids = tag
        self.assertEqual(self.file_of(self.attach(self.bill)).tag_ids, tag)
        self.journal.pan_in_documents = False
        self.assertFalse(self.file_of(self.attach(self.bill, "b.pdf")))

    def test_journal_without_documents(self):
        """Whoever sets up Accounting opens and copies a journal, with no Documents of their own."""
        self.journal.pan_document_tag_ids = self.env["dms.tag"].create(
            {"name": "Bills"}
        )
        boss = new_test_user(
            self.env,
            login="boss",
            groups="base.group_user,account.group_account_manager",
            company_id=self.env.company.id,
            company_ids=[(6, 0, self.env.company.ids)],
        )
        self.assertFalse(boss.has_group("dms.group_dms_user"))
        journal = self.journal.with_user(boss)
        with Form(journal) as form:
            self.assertEqual(form.pan_document_tag_ids[0].name, "Bills")
        copy = journal.copy({"code": "IMP"})
        self.assertEqual(copy.sudo().pan_document_tag_ids.name, "Bills")

    def test_another_journal(self):
        dms_file = self.file_of(self.attach(self.bill))
        other = self.journal.copy({"code": "IMP"})
        other.name = "Import bills"
        self.bill.journal_id = other
        self.assertEqual(dms_file.directory_id.name, "Import bills")
        other.name = "Imported bills"
        self.assertEqual(dms_file.directory_id.name, "Imported bills")

    def test_two_companies(self):
        other = self.setup_other_company()
        bill = self.init_invoice("in_invoice", amounts=[10], company=other["company"])
        dms_file = self.file_of(self.attach(bill))
        self.assertTrue(dms_file)
        self.assertFalse(dms_file.with_user(self.biller).has_access("read"))

    def test_bank_statement(self):
        journal = self.company_data["default_journal_bank"]
        statement = self.env["account.bank.statement"].create(
            {
                "name": "May",
                "line_ids": [
                    (
                        0,
                        0,
                        {"journal_id": journal.id, "date": "2026-05-01", "amount": 1},
                    )
                ],
            }
        )
        attachment = self.attach(statement, "may.xml")
        self.assert_folder_of(self.file_of(attachment).directory_id, journal)

    def test_deleted_bill(self):
        dms_file = self.file_of(self.attach(self.bill))
        folder = dms_file.directory_id
        self.bill.unlink()
        self.assertFalse(dms_file.exists())
        self.assertTrue(folder.exists())

    def test_deleted_file(self):
        """As everywhere: the attachment of the record stays or goes with the file
        the way it does on any record, for who may change the bill."""
        attachment = self.attach(self.bill)
        dms_file = self.file_of(attachment)
        with self.assertRaises(AccessError):
            dms_file.with_user(self.reader).unlink()
        dms_file.with_user(self.biller).unlink()
        self.assertFalse(dms_file.exists())

    def test_moved_out_it_is_a_file_of_its_own(self):
        attachment = self.attach(self.bill)
        dms_file = self.file_of(attachment)
        dms_file.directory_id = self.company_folder
        self.assertFalse(dms_file.pan_of_model)
        self.assertEqual(dms_file.pan_record_ref, self.bill)
        self.assertTrue(attachment.exists())
        dms_file.content = base64.b64encode(b"new")
        self.assertEqual(attachment.raw, b"x")

    def test_button_on_the_bill(self):
        attachment = self.attach(self.bill)
        self.attach(self.init_invoice("in_invoice", amounts=[5]), "other.pdf")
        action = self.bill.with_user(self.biller).action_pan_documents()
        files = self.env["dms.file"].with_user(self.biller).search(action["domain"])
        self.assertEqual(files.sudo().attachment_id, attachment)

    def test_create_bill(self):
        partner = self.partner_a
        dms_file = self.own_file(pan_partner_id=partner.id)
        action = dms_file.with_user(self.biller).action_pan_create_move("in_invoice")
        bill = self.env["account.move"].browse(action["res_id"])
        self.assertEqual(bill.move_type, "in_invoice")
        self.assertEqual(bill.partner_id, partner)
        self.assertEqual(bill.message_main_attachment_id.raw, b"%PDF-1.4")
        self.assertEqual(dms_file.pan_record_ref, bill)
        self.assertTrue(self.file_of(bill.message_main_attachment_id))
        with self.assertRaisesRegex(UserError, "already"):
            dms_file.action_pan_create_move("in_invoice")

    def test_the_bill_of_another_company_is_not_named(self):
        other = self.env["res.company"].create({"name": "Other"})
        journal = self.env["account.journal"].create(
            {"name": "Theirs", "type": "purchase", "code": "TH", "company_id": other.id}
        )
        bill = self.env["account.move"].create(
            {"move_type": "in_invoice", "journal_id": journal.id, "ref": "SECRET-1"}
        )
        dms_file = self.own_file()
        dms_file.pan_record_ref = bill
        with self.assertRaisesRegex(UserError, "belongs to an entry already"):
            dms_file.with_user(self.biller).action_pan_create_move("in_invoice")

    def test_create_each_kind(self):
        for kind in ("in_refund", "out_invoice", "out_refund"):
            files = self.own_file(f"{kind} a.pdf") | self.own_file(f"{kind} b.pdf")
            action = files.action_pan_create_move(kind)
            moves = self.env["account.move"].search(action["domain"])
            self.assertEqual(moves.mapped("move_type"), [kind, kind])

    def test_create_bill_needs_the_right(self):
        with self.assertRaises(AccessError):
            self.own_file().with_user(self.clerk).action_pan_create_move("in_invoice")

    def test_uninstall(self):
        attachment = self.attach(self.bill)
        dms_file = self.file_of(attachment)
        uninstall_hook(self.env(su=True))
        self.assertFalse(dms_file.exists())
        self.assertEqual(attachment.raw, b"x")
        self.assertTrue(self.bill.exists())
