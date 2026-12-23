# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64

from odoo.fields import Command

from ..hooks import KEPT, post_init_hook, uninstall_hook
from .common import DocumentsCase

ROLES = ("dms.storage", "dms.directory", "dms.access.group")


class TestUninstall(DocumentsCase):
    """What the hooks do; tools/ci_test.sh does a real uninstall."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Group = cls.env["dms.access.group"]
        cls.records = cls.env["dms.storage"].search([("pan_role", "=", "records")])

    def forget(self):
        """The columns of this module go with it."""
        roles = {}
        for model in ROLES:
            records = self.env[model].search([("pan_role", "!=", False)])
            roles[model] = {one.id: one.pan_role for one in records}
            records.pan_role = False
        self.env.flush_all()
        self.env.invalidate_all()
        return roles

    def roles(self):
        return {
            model: {
                one.id: one.pan_role
                for one in self.env[model].search([("pan_role", "!=", False)])
            }
            for model in ROLES
        }

    def file(self, folder, name, **values):
        content = base64.b64encode(b"x")
        return self.File.create(
            dict(values, name=name, directory_id=folder.id, content=content)
        )

    def test_there_and_back(self):
        purchases = self.folder("purchases")
        group = self.Group.create({"name": "Pay"})
        only = [Command.set(group.ids)]
        salary = self.file(purchases, "salary.txt", pan_access_group_ids=only)
        plain = self.file(purchases, "plain.txt")
        partner = self.company()
        partner.message_post(body="x", attachments=[("m.txt", b"m")])
        folder = self.folder_of(partner)
        folder.access_token = "customer"
        self.folder("company").access_token = "all"
        self.folder("inbox").access_token = "inbox"
        self.folder("inbox").alias_contact = "partners"

        uninstall_hook(self.env)
        self.assertFalse(self.records.inherit_access_from_parent_record)
        self.assertFalse(folder.access_token)
        self.assertFalse(self.folder("company").access_token)
        self.assertFalse(self.folder("inbox").access_token)
        self.assertEqual(self.folder("inbox").alias_contact, "followers")
        closed = salary.directory_id
        self.assertEqual(closed.parent_id, purchases)
        self.assertEqual(closed.complete_group_ids.mapped("pan_role"), ["manager"])
        self.assertEqual(plain.directory_id, purchases)

        roles = self.forget()
        salary.pan_access_group_ids = False
        folders = self.Directory.search_count([])
        post_init_hook(self.env)
        self.assertEqual(self.roles(), roles)
        self.assertEqual(self.Directory.search_count([]), folders - 1)
        self.assertTrue(self.records.inherit_access_from_parent_record)
        self.assertEqual(self.folder("inbox").alias_contact, "partners")
        self.assertEqual(salary.directory_id, purchases)
        self.assertEqual(salary.pan_access_group_ids, group)
        self.assertFalse(self.env["ir.config_parameter"].get_param(KEPT))

    def test_every_link_ends(self):
        inbox = self.folder("inbox")
        files = {name: self.file(inbox, name) for name in ("on", "over", "archived")}
        for name, one in files.items():
            one.access_token = name
        files["over"].pan_link_until = "2020-01-01"
        files["archived"].action_archive()
        purchases = self.folder("purchases")
        purchases.write({"access_token": "p", "pan_link_until": "2020-01-01"})
        self.env.flush_all()
        uninstall_hook(self.env)
        for model in ("dms.file", "dms.directory"):
            everything = self.env[model].with_context(active_test=False)
            self.assertFalse(everything.search([("access_token", "!=", False)]))

    def test_an_archived_file_with_the_name_of_a_newer_one(self):
        inbox = self.folder("inbox")
        self.env["res.company"].create({"name": "Second Company"})
        group = self.Group.create({"name": "Pay"})
        for values in (
            {"pan_company_id": self.env.company.id},
            {"pan_access_group_ids": [Command.set(group.ids)]},
        ):
            old = self.file(inbox, "price.txt", **values)
            old.action_archive()
            self.env.invalidate_all()
            new = self.file(inbox, "price.txt", **values)
            self.env.invalidate_all()
            uninstall_hook(self.env)
            self.assertEqual((old.name, new.name), ("price(1).txt", "price.txt"))
            self.assertNotEqual(new.directory_id, inbox)
            self.assertEqual(old.directory_id, new.directory_id)

    def test_an_archived_file_with_the_longest_name(self):
        inbox = self.folder("inbox")
        self.env["res.company"].create({"name": "Second Company"})
        name = "n" * 251 + ".txt"
        old = self.file(inbox, name, pan_company_id=self.env.company.id)
        old.action_archive()
        self.env.invalidate_all()
        new = self.file(inbox, name, pan_company_id=self.env.company.id)
        self.env.invalidate_all()
        uninstall_hook(self.env)
        self.assertEqual(new.name, name)
        self.assertTrue(old.name.endswith("n(1).txt"))
        self.assertEqual(old.directory_id, new.directory_id)

    def test_groups_gone_in_between(self):
        group = self.Group.create({"name": "Pay"})
        only = [Command.set(group.ids)]
        salary = self.file(self.folder("inbox"), "s.txt", pan_access_group_ids=only)
        uninstall_hook(self.env)
        closed = salary.directory_id
        salary.pan_access_group_ids = False
        group.unlink()
        self.forget()
        with self.assertLogs("odoo.addons.pan_documents.hooks", "WARNING"):
            post_init_hook(self.env)
        self.assertEqual(salary.directory_id, closed)
        self.assertFalse(closed.inherit_group_ids)

    def test_deleted_before_stays_deleted(self):
        self.folder("purchases").unlink()
        uninstall_hook(self.env)
        self.forget()
        post_init_hook(self.env)
        self.assertFalse(self.folder("purchases"))

    def test_left_by_an_earlier_version(self):
        """1.3.0 kept nothing at its uninstall but the list of what it made."""
        if self.env["res.company"].search_count([]) > 1:
            self.skipTest("more than one company")
        dms_file = self.file(self.folder("inbox"), "in.txt")
        dms_file.pan_company_id = False
        roles = self.forget()
        post_init_hook(self.env)
        self.assertEqual(self.roles(), roles)
        self.assertEqual(dms_file.pan_company_id, self.env.company)
        self.assertFalse(self.folder("inbox").pan_company_id)

    def test_companies_get_their_own_storage(self):
        other = self.env["res.company"].create({"name": "Second Company"})
        purchases = self.folder("purchases")
        folder = self.Directory.create(
            {"name": "Ours", "parent_id": purchases.id, "pan_company_id": other.id}
        )
        inside = self.file(folder, "in.txt")
        loose = self.file(purchases, "loose.txt", pan_company_id=other.id)
        shared = self.file(purchases, "shared.txt")
        uninstall_hook(self.env)
        self.assertFalse(folder.exists())
        self.assertEqual(shared.directory_id, purchases)
        for dms_file, path in (
            (inside, "Company / Purchases / Ours"),
            (loose, "Company / Purchases"),
        ):
            self.assertEqual(dms_file.storage_id.company_id, other)
            self.assertEqual(dms_file.directory_id.complete_name, path)
            self.assertEqual(
                dms_file.directory_id.complete_group_ids, purchases.complete_group_ids
            )
