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

    def test_sale_order_gets_a_folder(self):
        order = self.order()
        folder = self.folder_of(order)
        self.assertEqual(folder.parent_id, self.folder("sales"))
        self.assertEqual(folder.name, order.display_name)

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
