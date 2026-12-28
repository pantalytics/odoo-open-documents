# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Which file holds which attachment, and what goes with it."""

import base64

from odoo.exceptions import UserError
from odoo.fields import Command

from .common import DocumentsCase


class TestContent(DocumentsCase):
    def content(self, dms_file):
        self.env.flush_all()
        self.env.invalidate_all()
        return base64.b64decode(dms_file.content)

    def customer_file(self, partner, name="contract.txt", content=b"signed"):
        message = partner.message_post(body="x", attachments=[(name, content)])
        dms_file = self.File.search(
            [
                ("directory_id", "=", self.folder_of(partner).id),
                ("attachment_id", "in", message.attachment_ids.ids),
            ]
        )
        self.assertEqual(len(dms_file), 1)
        return dms_file

    def bill_pdf(self):
        return self.env["ir.attachment"].create(
            {
                "name": "bill.pdf",
                "raw": b"%PDF",
                "res_model": "res.users",
                "res_id": self.env.uid,
            }
        )

    def test_copy_has_its_own_content(self):
        partner = self.company()
        dms_file = self.customer_file(partner)
        attachment = dms_file.attachment_id
        copied = dms_file.copy()
        self.assertNotEqual(copied.attachment_id, attachment)
        self.assertEqual(copied.attachment_id.res_id, partner.id)
        copied.unlink()
        self.assertTrue(attachment.exists())
        self.assertEqual(self.content(dms_file), b"signed")
        elsewhere = dms_file.copy({"directory_id": self.folder("purchases").id})
        self.assertFalse(elsewhere.attachment_id)
        dms_file.unlink()
        self.assertEqual(self.content(elsewhere), b"signed")

    def test_two_files_on_one_attachment(self):
        """As an earlier version could leave them."""
        partner = self.company()
        dms_file = self.customer_file(partner)
        attachment = dms_file.attachment_id
        twin = self.File.create(
            {
                "name": "twin.txt",
                "directory_id": dms_file.directory_id.id,
                "attachment_id": attachment.id,
            }
        )
        twin.unlink()
        self.assertTrue(attachment.exists())
        self.assertTrue(dms_file.exists())
        dms_file.unlink()
        self.assertFalse(attachment.exists())

    def test_moved_out_of_the_customer(self):
        partner = self.company()
        dms_file = self.customer_file(partner)
        attachment = dms_file.attachment_id
        dms_file.directory_id = self.folder("purchases")
        self.assertFalse(dms_file.attachment_id)
        self.assertEqual(self.content(dms_file), b"signed")
        self.assertTrue(attachment.exists())
        # Documents does not bring the attachment back in; deleting it leaves ours.
        partner.action_pan_documents()
        self.assertFalse(self.folder_of(partner).file_ids)
        attachment.unlink()
        self.assertEqual(self.content(dms_file), b"signed")
        partner.unlink()
        self.assertEqual(self.content(dms_file), b"signed")

    def test_moved_to_another_customer(self):
        one, two = self.company("One"), self.company("Two")
        dms_file = self.customer_file(one)
        dms_file.directory_id = self.folder_of(two)
        self.assertEqual(dms_file.attachment_id.res_id, two.id)
        one.unlink()
        self.assertEqual(self.content(dms_file), b"signed")

    def test_a_bill_keeps_its_pdf(self):
        pdf = self.bill_pdf()
        dms_file = self.File.create(
            {
                "name": "bill.pdf",
                "directory_id": self.folder("purchases").id,
                "attachment_id": pdf.id,
            }
        )
        dms_file.directory_id = self.folder_of(self.company())
        self.assertEqual(dms_file.attachment_id, pdf)
        dms_file.unlink()
        self.assertTrue(pdf.exists())

    def test_new_content_is_in_the_chatter(self):
        dms_file = self.customer_file(self.company())
        attachment = dms_file.attachment_id
        dms_file.content = base64.b64encode(b"new terms")
        self.assertEqual(self.content(dms_file), b"new terms")
        self.assertEqual(attachment.raw, b"new terms")
        self.assertEqual(dms_file.attachment_id, attachment)
        self.assertEqual(dms_file.size, 9)
        self.assertFalse(dms_file.content_file)

    def test_new_content_leaves_the_bill_alone(self):
        pdf = self.bill_pdf()
        dms_file = self.File.create(
            {
                "name": "bill.pdf",
                "directory_id": self.folder("purchases").id,
                "attachment_id": pdf.id,
            }
        )
        dms_file.content = base64.b64encode(b"notes")
        self.assertEqual(self.content(dms_file), b"notes")
        self.assertEqual(pdf.raw, b"%PDF")

    def merge(self, sources, target):
        wizard = self.env["base.partner.merge.automatic.wizard"]
        wizard._merge((sources | target).ids, target)
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertFalse(sources.exists())

    def test_merged_contact_keeps_its_files(self):
        one, two = self.company("Acme"), self.company("Acme BV")
        mine = self.customer_file(two, content=b"two")
        dms_file = self.customer_file(one, content=b"one")
        attachment = dms_file.attachment_id
        old = self.folder_of(one)
        archived = self.customer_file(one, "old.txt", b"old")
        archived.active = False
        folder = self.Directory.create(
            {
                "name": "Drawings",
                "parent_id": old.id,
                "model_id": old.model_id.id,
                "res_id": one.id,
            }
        )
        drawing = self.File.create(
            {
                "name": "d.txt",
                "directory_id": folder.id,
                "content": base64.b64encode(b"drawing"),
            }
        )
        self.merge(one, two)
        there = self.folder_of(two)
        self.assertFalse(old.exists())
        self.assertEqual(
            sorted(there.file_ids.mapped("name")), ["contract(1).txt", "contract.txt"]
        )
        self.assertEqual(self.content(dms_file), b"one")
        self.assertEqual(self.content(mine), b"two")
        self.assertEqual(attachment.res_id, two.id)
        self.assertEqual(archived.directory_id, there)
        self.assertEqual(folder.parent_id, there)
        self.assertEqual(folder.res_id, two.id)
        self.assertEqual(self.content(drawing), b"drawing")

    def test_merged_contacts_and_who_sees_what(self):
        """Somebody from outside has the folder of one of the two. They get no more by the merge, and no less."""
        guest = self.env["res.partner"].create(
            {"name": "Guest", "email": "guest@example.com"}
        )
        Access = self.env["pan.documents.access"]
        for shared in ("gone", "kept"):
            with self.subTest(shared=shared):
                one, two = self.company("Acme"), self.company("Acme BV")
                theirs, ours = self.customer_file(one), self.customer_file(two)
                folder = self.folder_of(one if shared == "gone" else two)
                row = Access._pan_give(folder, guest, "view")
                inside = folder.file_ids
                self.merge(one, two)
                self.assertEqual(row.directory_id, folder)
                self.assertEqual(folder.file_ids, inside)
                self.assertNotEqual(theirs.directory_id, ours.directory_id)
                folders = theirs.directory_id | ours.directory_id
                self.assertEqual(folders.mapped("res_id"), [two.id] * 2)
                self.assertEqual(len(set(folders.mapped("name"))), 2)

    def test_merged_contact_keeps_what_was_said_in_its_folder(self):
        one, two = self.company("Acme"), self.company("Acme BV")
        self.customer_file(one)
        self.customer_file(two)
        note = self.folder_of(one).message_post(body="Signed on paper too")
        self.merge(one, two)
        self.assertEqual(note.res_id, self.folder_of(two).id)

    def test_merged_into_a_contact_without_a_folder(self):
        one = self.company("Acme")
        two = self.env["res.partner"].create({"name": "Jo Person"})
        dms_file = self.customer_file(one)
        self.merge(one, two)
        self.assertEqual(self.folder_of(two), dms_file.directory_id)
        self.assertEqual(self.content(dms_file), b"signed")

    def test_folder_with_an_archived_file(self):
        manager = self.user("ct_manager", "base.group_user,dms.group_dms_manager")
        folder = self.Directory.create(
            {"name": "Old", "parent_id": self.folder("purchases").id}
        )
        values = {"directory_id": folder.id, "content": base64.b64encode(b"x")}
        archived = self.File.create(dict(values, name="a.txt", active=False))
        folder.with_user(manager).unlink()
        self.assertFalse(archived.exists())

    def test_folder_with_a_file_one_cannot_open(self):
        manager = self.user("ct_manager", "base.group_user,dms.group_dms_manager")
        folder = self.Directory.create(
            {"name": "Old", "parent_id": self.folder("purchases").id}
        )
        nobody = self.env["dms.access.group"].create({"name": "Others"})
        self.File.create(
            {
                "name": "b.txt",
                "directory_id": folder.id,
                "content": base64.b64encode(b"x"),
                "pan_access_group_ids": [Command.set(nobody.ids)],
            }
        )
        with self.assertRaisesRegex(UserError, "cannot open"):
            folder.with_user(manager).unlink()

    def test_deleting_ones_own_attachment(self):
        """Also without the Documents app."""
        employee = self.user("ct_plain", "base.group_user,base.group_partner_manager")
        partner = self.company()
        attachment = (
            self.env["ir.attachment"]
            .with_user(employee)
            .create(
                {
                    "name": "wrong.pdf",
                    "raw": b"x",
                    "res_model": "res.partner",
                    "res_id": partner.id,
                }
            )
        )
        self.assertTrue(self.folder_of(partner).file_ids)
        attachment.unlink()
        self.assertFalse(self.folder_of(partner).file_ids)
