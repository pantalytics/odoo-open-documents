# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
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
