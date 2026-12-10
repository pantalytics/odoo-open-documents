# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from .common import DocumentsCase


class TestSetup(DocumentsCase):
    def test_company_storage_and_folders(self):
        storage = self.env["dms.storage"].search([("pan_role", "=", "company")])
        self.assertEqual(storage.name, "Company")
        self.assertEqual(storage.save_type, "file")
        root = self.folder("company")
        self.assertTrue(root.is_root_directory)
        self.assertEqual(root.storage_id, storage)
        for role, name in (("inbox", "Inbox"), ("purchases", "Purchases")):
            folder = self.folder(role)
            self.assertEqual(folder.name, name)
            self.assertEqual(folder.parent_id, root)

    def test_records_storage_and_roots(self):
        storage = self.env["dms.storage"].search([("pan_role", "=", "records")])
        self.assertEqual(storage.name, "Customers and projects")
        self.assertEqual(storage.save_type, "attachment")
        self.assertTrue(storage.inherit_access_from_parent_record)
        self.assertTrue(storage.include_message_attachments)
        expected = {"res.partner": "Customers"}
        if "project.project" in self.env:
            expected["project.project"] = "Projects"
        if "sale.order" in self.env:
            expected["sale.order"] = "Sales"
        self.assertEqual(set(storage.model_ids.mapped("model")), set(expected))
        for model, name in expected.items():
            root = self.setup._pan_root(model)
            self.assertEqual(root.name, name)
            self.assertTrue(root.is_root_directory)
            self.assertEqual(root.res_model, model)
            self.assertEqual(root.storage_id, storage)

    def test_access_groups(self):
        Group = self.env["dms.access.group"]
        user = Group.search([("pan_role", "=", "user")])
        manager = Group.search([("pan_role", "=", "manager")])
        self.assertEqual(user.name, "Documents user")
        self.assertEqual(manager.name, "Documents manager")
        self.assertEqual(user.group_ids, self.env.ref("dms.group_dms_user"))
        self.assertEqual(manager.group_ids, self.env.ref("dms.group_dms_manager"))
        self.assertTrue(user.perm_create and user.perm_write)
        self.assertFalse(user.perm_unlink)
        self.assertTrue(manager.perm_unlink)
        self.assertEqual(self.folder("company").group_ids, user | manager)
        self.assertEqual(self.folder("inbox").complete_group_ids, user | manager)

    def test_inbox_alias(self):
        inbox = self.folder("inbox")
        self.assertEqual(inbox.alias_name, "documents")
        self.assertEqual(inbox.alias_process, "files")
        self.assertEqual(inbox.alias_contact, "partners")

    def test_buttons(self):
        for model, xml_id in (
            ("res.partner", "pan_documents.button_res_partner"),
            ("project.project", "pan_documents.button_project_project"),
            ("sale.order", "pan_documents.button_sale_order"),
        ):
            if model not in self.env:
                continue
            view = self.env.ref(xml_id)
            self.assertEqual(view.model, model)
            arch = self.env[model].get_view(view_type="form")["arch"]
            self.assertIn("action_pan_documents", arch)

    def test_ensure_is_idempotent(self):
        counts = [
            self.env[m].search_count([])
            for m in ("dms.storage", "dms.directory", "dms.access.group", "ir.ui.view")
        ]
        self.setup._pan_ensure()
        self.setup._pan_ensure()
        self.assertEqual(
            counts,
            [
                self.env[m].search_count([])
                for m in (
                    "dms.storage",
                    "dms.directory",
                    "dms.access.group",
                    "ir.ui.view",
                )
            ],
        )

    def test_ensure_finds_renamed_folders(self):
        self.folder("inbox").name = "Scans"
        self.folder("company").name = "Shared"
        self.setup._pan_ensure()
        self.assertEqual(len(self.folder("inbox")), 1)
        self.assertEqual(len(self.folder("company")), 1)

    def test_onboarding_done(self):
        self.assertEqual(self.env.company.documents_onboarding_state, "done")

    def test_a_group_of_the_same_name_is_left_alone(self):
        Group = self.env["dms.access.group"]
        Group.search([("pan_role", "!=", False)]).pan_role = False
        theirs = Group.search([("name", "=", "Documents user")])
        theirs.write({"perm_unlink": True, "group_ids": [(5, 0, 0)]})
        self.setup._pan_ensure()
        self.assertTrue(theirs.perm_unlink)
        self.assertFalse(theirs.group_ids)
        self.assertFalse(theirs.pan_role)
        ours = Group.search([("pan_role", "=", "user")])
        self.assertNotEqual(ours, theirs)
        self.assertEqual(ours.name, "Documents user(1)")
        self.assertEqual(ours.group_ids, self.env.ref("dms.group_dms_user"))
