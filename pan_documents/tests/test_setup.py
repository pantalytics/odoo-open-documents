# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
from unittest.mock import patch

from odoo.exceptions import UserError, ValidationError
from odoo.modules.module import load_script
from odoo.tests import new_test_user
from odoo.tools import file_path

from ..hooks import ANALYZED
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

    def test_the_menu_has_our_icon(self):
        menu = self.env.ref("dms.main_menu_dms")
        self.assertEqual(menu.web_icon, "pan_documents,static/description/icon.png")
        self.assertTrue(menu.web_icon_data)
        self.assertIn(menu, menu.with_user(self.env.ref("base.user_admin")).search([]))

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
        if "fsm.order" in self.env:
            expected["fsm.order"] = "Work Orders"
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
            ("fsm.order", "pan_documents.button_fsm_order"),
        ):
            if model not in self.env:
                continue
            view = self.env.ref(xml_id)
            self.assertEqual(view.model, model)
            arch = self.env[model].get_view(view_type="form")["arch"]
            self.assertIn("action_pan_documents", arch)

    def test_the_button_is_for_the_app(self):
        """A colleague without the Documents app has no button that fails."""
        for groups, shown in (
            ("base.group_user", False),
            ("base.group_user,dms.group_dms_user", True),
        ):
            user = self.user(f"button_{shown}", groups)
            Partner = self.env["res.partner"].with_user(user)
            arch = Partner.get_view(view_type="form")["arch"]
            self.assertEqual("action_pan_documents" in arch, shown)

    def test_the_button_of_an_earlier_version(self):
        view = self.env.ref("pan_documents.button_res_partner")
        ours = 'groups="dms.group_dms_user"'
        view.arch_db = view.arch_db.replace(ours, 'groups="base.group_user"')
        path = "pan_documents/migrations/19.0.1.7.0/post-migrate.py"
        self.env.flush_all()
        # The app of a button may be loaded after this one.
        self.env.cr.execute(
            "UPDATE ir_ui_view SET model = 'not.loaded' WHERE id = %s", [view.id]
        )
        migration = load_script(file_path(path), "pan_button")
        migration.migrate(self.env.cr, "19.0.1.6.0")
        self.env.invalidate_all()
        self.assertIn(ours, view.arch_db)
        self.assertNotIn("base.group_user", view.arch_db)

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

    def test_deleted_stays_deleted(self):
        """The setup runs on every start and upgrade: what a manager deleted
        does not come back, and nothing stops."""
        self.folder("inbox").unlink()
        self.folder("purchases").unlink()
        self.folder("customers").unlink()
        self.env["dms.access.group"].search([("pan_role", "!=", False)]).unlink()
        self.env.ref("pan_documents.button_res_partner").unlink()
        self.setup._pan_ensure()
        for role in ("inbox", "purchases", "customers"):
            self.assertFalse(self.folder(role))
        self.assertFalse(
            self.env["dms.access.group"].search([("pan_role", "!=", False)])
        )
        self.assertFalse(
            self.env.ref("pan_documents.button_res_partner", raise_if_not_found=False)
        )
        # Daily work goes on without the folder.
        partner = self.company("Later Ltd")
        partner.message_post(body="Hi", attachments=[("a.txt", b"a")])
        partner.name = "Later and Sons"
        with self.assertRaises(UserError):
            partner.action_pan_documents()

    def test_storages_deleted(self):
        storages = self.env["dms.storage"].search([("pan_role", "!=", False)])
        storages.root_directory_ids.unlink()
        storages.unlink()
        self.setup._pan_ensure()
        self.assertFalse(self.env["dms.storage"].search([("pan_role", "!=", False)]))
        self.assertFalse(self.folder("company"))

    def test_app_comes_back(self):
        """After an uninstall and an install Projects is made again."""
        self.require("project.project", "Project")
        self.folder("projects").unlink()
        available = type(self.setup)._pan_available
        with patch.object(
            type(self.setup), "_pan_available", lambda s: ["res.partner"]
        ):
            self.setup._pan_ensure()
        self.assertFalse(self.folder("projects"))
        self.assertIn("project.project", available(self.setup))
        self.setup._pan_ensure()
        self.assertTrue(self.folder("projects"))

    def test_onboarding_done(self):
        self.assertEqual(self.env.company.documents_onboarding_state, "done")

    def test_a_group_of_the_same_name_is_left_alone(self):
        Group = self.env["dms.access.group"]
        Group.search([("pan_role", "!=", False)]).pan_role = False
        theirs = Group.search([("name", "=", "Documents user")])
        theirs.write({"perm_unlink": True, "group_ids": [(5, 0, 0)]})
        self.setup._pan_set_made(set())
        self.setup._pan_ensure()
        self.assertTrue(theirs.perm_unlink)
        self.assertFalse(theirs.group_ids)
        self.assertFalse(theirs.pan_role)
        ours = Group.search([("pan_role", "=", "user")])
        self.assertNotEqual(ours, theirs)
        self.assertEqual(ours.name, "Documents user(1)")
        self.assertEqual(ours.group_ids, self.env.ref("dms.group_dms_user"))

    def test_a_deep_folder(self):
        """The path of a folder may be longer than an index can hold."""
        folder = self.folder("purchases")
        for number in range(16):
            name = f"{number} " + "".join(
                chr(0x4E00 + (number * 97 + i) % 20000) for i in range(80)
            )
            folder = folder.create({"name": name, "parent_id": folder.id})
        self.env.flush_all()
        self.assertGreater(len(folder.complete_name.encode()), 2704)
        with self.assertRaises(ValidationError):
            folder.create({"name": folder.name, "parent_id": folder.parent_id.id})

    def test_second_company(self):
        """Someone of a second company only does the same daily work."""
        other = self.env["res.company"].create({"name": "Second Company"})
        user = new_test_user(
            self.env,
            login="docs_second",
            groups="base.group_user,base.group_partner_manager,dms.group_dms_user",
            company_id=other.id,
            company_ids=[(6, 0, other.ids)],
        )
        purchases = self.folder("purchases").with_user(user)
        mine = purchases.env["dms.file"].create(
            {
                "name": "Quote.txt",
                "directory_id": purchases.id,
                "content": base64.b64encode(b"quote"),
            }
        )
        mine.name = "Quote 2.txt"
        folder = purchases.env["dms.directory"].create(
            {"name": "Ours", "parent_id": purchases.id}
        )
        mine.directory_id = folder
        partner = (
            self.env["res.partner"]
            .with_user(user)
            .create({"name": "Customer of two", "is_company": True})
        )
        partner.message_post(body="Hi", attachments=[("contract.txt", b"signed")])
        action = partner.action_pan_documents()
        files = self.File.with_user(user).search(action["domain"])
        self.assertEqual(files.mapped("name"), ["contract.txt"])
        self.assertEqual(files.content, base64.b64encode(b"signed"))

    def test_postgresql_counted_the_tables(self):
        """2026-12-27: without it an upload among five thousand files was slow."""
        self.env.cr.execute(
            "SELECT relname FROM pg_class WHERE relname = ANY(%s) AND reltuples < 0",
            [list(ANALYZED)],
        )
        self.assertFalse(self.env.cr.fetchall())
