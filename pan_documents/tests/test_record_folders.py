# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from unittest.mock import patch

from odoo.exceptions import UserError, ValidationError

from .common import DocumentsCase


class TestRecordFolders(DocumentsCase):
    def test_company_gets_a_folder(self):
        partner = self.company()
        folder = self.folder_of(partner)
        self.assertEqual(folder.name, "Acme Trading")
        self.assertEqual(folder.parent_id, self.folder("customers"))
        self.assertEqual((folder.res_model, folder.res_id), ("res.partner", partner.id))

    def test_person_does_not(self):
        person = self.env["res.partner"].create({"name": "Jane Doe"})
        self.assertFalse(self.folder_of(person))

    def test_same_name_twice(self):
        self.company("Twin")
        second = self.company("Twin")
        self.assertEqual(self.folder_of(second).name, "Twin(1)")

    def test_name_with_a_slash(self):
        partner = self.company("A/B Services")
        self.assertEqual(self.folder_of(partner).name, "A/B Services")

    def test_project_gets_a_folder(self):
        project = self.project()
        folder = self.folder_of(project)
        self.assertEqual(folder.parent_id, self.folder("projects"))
        self.assertEqual(folder.name, "Warehouse move")

    def test_a_quotation_gets_its_folder_when_confirmed(self):
        order = self.order()
        self.assertFalse(self.folder_of(order))
        product = self.env["product.product"].create({"name": "Widget"})
        order.order_line = [(0, 0, {"product_id": product.id, "product_uom_qty": 1})]
        order.action_confirm()
        folder = self.folder_of(order)
        self.assertEqual(folder.parent_id, self.folder("sales"))
        self.assertEqual(folder.name, order.display_name)

    def test_a_quotation_with_a_file_has_its_folder(self):
        order = self.order()
        order.message_post(body="x", attachments=[("draft.txt", b"d")])
        self.assertEqual(self.folder_of(order).parent_id, self.folder("sales"))

    def test_portal_or_public_creates_no_folder(self):
        portal = self.user("signup_portal", "base.group_portal")
        public = self.env.ref("base.public_user")
        for user in (portal, public):
            partner = (
                self.env["res.partner"]
                .with_user(user)
                .sudo()
                .create({"name": f"Shop {user.login}", "is_company": True})
            )
            self.assertFalse(self.folder_of(partner))
            # The Documents button and the first file still make one.
            partner.message_post(body="x", attachments=[("a.txt", b"a")])
            self.assertTrue(self.folder_of(partner))

    def test_numbered_twins(self):
        for _ in range(3):
            self.company("Triplet")
        third = self.company("Triplet(1)")
        names = (
            self.Directory.search([("parent_id", "=", self.folder("customers").id)])
            .filtered(lambda d: d.name.startswith("Triplet"))
            .mapped("name")
        )
        self.assertEqual(
            sorted(names), ["Triplet", "Triplet(1)", "Triplet(2)", "Triplet(3)"]
        )
        self.assertEqual(self.folder_of(third).name, "Triplet(3)")

    def test_a_rename_renames_the_folder(self):
        partner = self.company("Old Name")
        self.company("New Name")
        partner.name = "New Name"
        self.assertEqual(self.folder_of(partner).name, "New Name(1)")
        partner.name = "Newer"
        self.assertEqual(self.folder_of(partner).name, "Newer")
        project = self.project("Old plan")
        project.name = "New plan"
        self.assertEqual(self.folder_of(project).name, "New plan")

    def test_a_deleted_record_takes_its_folder(self):
        # dms's own base.unlink removes a deleted record's folder and files.
        partner = self.company("Gone")
        partner.message_post(body="x", attachments=[("gone.txt", b"g")])
        folder = self.folder_of(partner)
        partner.unlink()
        self.assertFalse(folder.exists())

    def test_a_deleted_quotation_leaves_nothing(self):
        order = self.order()
        before = self.Directory.search_count([])
        order.unlink()
        self.assertEqual(self.Directory.search_count([]), before)

    def test_button_opens_the_folder(self):
        partner = self.company()
        action = partner.action_pan_documents()
        folder = self.folder_of(partner)
        self.assertEqual(action["res_model"], "dms.file")
        self.assertEqual(action["domain"], [("directory_id", "in", folder.ids)])
        self.assertEqual(action["context"]["default_directory_id"], folder.id)

    def test_button_makes_a_persons_folder(self):
        person = self.env["res.partner"].create({"name": "Jane Doe"})
        action = person.action_pan_documents()
        folder = self.folder_of(person)
        self.assertTrue(folder)
        self.assertEqual(action["context"]["default_directory_id"], folder.id)

    def test_a_customer_made_from_a_quotation(self):
        """The field Customer of a quotation asks for the address in the name."""
        Partner = self.env["res.partner"].with_context(show_address=1)
        values = {"name": "Quoted BV", "is_company": True, "street": "Kade 1"}
        partner = Partner.create(values)
        self.assertIn("Kade 1", partner.display_name)
        self.assertEqual(self.folder_of(partner).name, "Quoted BV")
        partner.name = "Quoted NV"
        self.assertEqual(self.folder_of(partner).name, "Quoted NV")
        person = Partner.create({"name": "Jane Doe", "street": "Kade 2"})
        person.message_post(body="x", attachments=[("a.txt", b"a")])
        self.assertEqual(self.folder_of(person).name, "Jane Doe")

    def test_a_customer_folder_does_not_go_into_another(self):
        """It would be deleted with the other customer."""
        one, other = self.company("One"), self.company("Other")
        folder, there = self.folder_of(one), self.folder_of(other)
        for group in ("dms.group_dms_user", "dms.group_dms_manager"):
            user = self.user(
                f"rf_{group}", f"base.group_user,base.group_partner_manager,{group}"
            )
            with self.assertRaisesRegex(UserError, "stays where it is"):
                folder.with_user(user).write({"parent_id": there.id})
        self.assertEqual(folder.parent_id, self.folder("customers"))

    def test_an_app_that_is_gone_leaves_no_folders(self):
        """Its records are gone, and after an install their ids come again."""
        project = self.project("Secret plan")
        filled = self.project("With a file")
        folder, full = self.folder_of(project), self.folder_of(filled)
        self.File.create({"name": "a.txt", "directory_id": full.id, "content": b"eA=="})
        root = self.folder("projects")
        self.setup._pan_forget_uninstalled()
        self.assertTrue(folder.exists())
        # What an uninstall of Project leaves: Odoo takes the model away.
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE dms_directory SET model_id = NULL WHERE res_model = %s",
            ["project.project"],
        )
        self.env.invalidate_all()
        available = [m for m in self.setup._pan_available() if m != "project.project"]
        Setup = self.env.registry["pan.documents.setup"]
        with patch.object(Setup, "_pan_available", lambda self: available):
            self.setup._pan_forget_uninstalled()
        self.assertFalse(folder.exists())
        self.assertTrue(full.exists())
        self.assertTrue(root.exists())
        # And back.
        self.setup._pan_ensure()
        self.assertEqual(self.folder_of(self.project("Next")).parent_id, root)
        self.assertEqual(full.model_id, root.model_id)

    def test_a_file_or_folder_in_the_wrong_place(self):
        user = self.user("rf_place", "base.group_user,dms.group_dms_user")
        root, below = self.folder("customers"), self.folder_of(self.company())
        with self.assertRaisesRegex(ValidationError, "folder of one customer"):
            self.File.with_user(user).create(
                {"name": "a.txt", "directory_id": root.id, "content": b"eA=="}
            )
        for parent in (root, below):
            with self.assertRaisesRegex(ValidationError, "cannot make a folder here"):
                self.Directory.with_user(user).create(
                    {"name": "Sub", "parent_id": parent.id}
                )
