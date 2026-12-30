# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Who fills in which field of what dms has."""

import base64
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError
from odoo.fields import Command

from .common import DocumentsCase

CONTENT = base64.b64encode(b"plan")
MODELS = (
    "dms.directory",
    "dms.file",
    "dms.storage",
    "dms.access.group",
    "dms.category",
    "dms.tag",
)


class TestFields(DocumentsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        groups = "base.group_user,dms.group_dms_user"
        cls.maker = cls.user(cls, "fi_maker", groups)
        cls.manager = cls.user(cls, "fi_manager", "dms.group_dms_manager")
        cls.top = cls.Directory.with_user(cls.maker).create(
            {"name": "Plans", "parent_id": cls.folder(cls, "company").id}
        )
        cls.file = cls.File.with_user(cls.maker).create(
            {"name": "plan.txt", "directory_id": cls.top.id, "content": CONTENT}
        )
        cls.category = cls.env["dms.category"].create({"name": "Drawings"})
        cls.tag = cls.env["dms.tag"].create({"name": "Urgent"})
        cls.records = {
            "dms.directory": cls.top,
            "dms.file": cls.file,
            "dms.storage": cls.top.sudo().storage_id,
            "dms.access.group": cls.env["dms.access.group"].create({"name": "Few"}),
            "dms.category": cls.category,
            "dms.tag": cls.tag,
        }
        cls.env.flush_all()

    def refused(self, way, why=None):
        with (
            self.subTest(why),
            self.assertRaises(AccessError),
            self.env.cr.savepoint() as savepoint,
        ):
            way()
            self.env.flush_all()
            # Let through: nothing of it stays for the next one.
            savepoint.rollback()
            self.env.invalidate_all()

    def another(self, record, name):
        """A value for this field that it does not have now."""
        field = record._fields[name]
        now = record.sudo()[name]
        if field.type in ("one2many", "many2many"):
            return [Command.create({})]
        if field.type == "many2one":
            Model = self.env[field.comodel_name].sudo()
            if "active" in Model._fields:
                Model = Model.with_context(active_test=False)
            return Model.search([("id", "!=", now.id)], limit=1).id or 999999
        if field.type == "selection":
            values = field.get_values(self.env)
            return next(value for value in values if value != now)
        if field.type == "boolean":
            return not now
        if field.type in ("integer", "float", "many2one_reference"):
            return (now or 0) + 7
        if field.type == "date":
            return fields.Date.today()
        if field.type == "datetime":
            return "2020-01-01 00:00:00"
        if field.type == "reference":
            return f"res.partner,{self.env.company.partner_id.id}"
        if field.type in ("binary", "image"):
            return base64.b64encode(b"other")
        return "Other"

    def test_every_other_field_is_refused(self):
        """Every field that keeps something and is not on the list of what a
        user fills in, whichever module it is from."""
        by_odoo = {"id", "create_uid", "create_date", "write_uid", "write_date"}
        for model in MODELS:
            record = self.records[model].with_user(self.maker)
            allowed = getattr(record, "_pan_user_fields", frozenset())
            names = {
                name
                for name, field in record._fields.items()
                if (field.store or field.inverse) and not field.manual
            }
            self.assertFalse(allowed - names, "On the list, and no such field")
            for name in sorted(names - allowed - by_odoo):
                value = self.another(record, name)
                self.refused(
                    lambda r=record, n=name, v=value: r.write({n: v}), (model, name)
                )

    def test_a_folder_stays_where_it_is(self):
        folder = self.top.with_user(self.maker)
        storage = folder.sudo().storage_id.id
        self.refused(lambda: folder.write({"is_root_directory": True}))
        self.refused(
            lambda: folder.write({"is_root_directory": True, "parent_id": False})
        )
        for values in (
            {"is_root_directory": True, "storage_id": storage},
            {"is_root_directory": True, "parent_id": folder.id},
        ):
            values = dict(values, name="New")
            self.refused(lambda v=values: folder.create(v), "create")
            self.refused(lambda v=values: folder.copy(v), "copy")
        inside = Command.create({"name": "In", "is_root_directory": True})
        self.refused(lambda: folder.write({"child_directory_ids": [inside]}))
        self.refused(
            lambda: folder.with_context(default_is_root_directory=True).create(
                {"name": "New", "storage_id": storage}
            )
        )
        for user in (self.maker, self.manager):
            self.top.with_user(user).check_access("read")
            self.assertIn(self.top, self.Directory.with_user(user).search([]))

    def test_a_manager_makes_a_top_folder(self):
        values = {"name": "Own", "is_root_directory": True}
        values["storage_id"] = self.top.sudo().storage_id.id
        values["group_ids"] = [Command.set(self.top.sudo().complete_group_ids.ids)]
        folder = self.Directory.with_user(self.manager).create(values)
        self.assertTrue(folder.is_root_directory)
        folder.write({"alias_contact": "followers", "alias_process": "files"})

    def test_who_may_mail_to_a_folder(self):
        folder = self.top.with_user(self.maker)
        folder.sudo().write({"alias_name": "plans", "alias_contact": "followers"})
        for name, value in (
            ("alias_contact", "everyone"),
            ("alias_name", "other"),
            ("alias_process", "files"),
        ):
            self.refused(lambda n=name, v=value: folder.write({n: v}), name)
            value = "partners" if name == "alias_contact" else value
            values = {"name": "New", "parent_id": self.top.id, name: value}
            self.refused(lambda v=values: folder.create(v), name)
        # What the form sends back is no change.
        folder.write({"name": "Plans 2", "alias_contact": "followers"})
        new = folder.create(
            {
                "name": "New",
                "parent_id": folder.id,
                "is_root_directory": False,
                "storage_id": folder.sudo().storage_id.id,
                "alias_name": False,
                "alias_contact": "everyone",
                "alias_process": "directory",
            }
        )
        self.assertFalse(new.alias_name)

    def test_a_copy_takes_no_address_along(self):
        self.top.sudo().write({"alias_process": "files"})
        copied = self.top.with_user(self.maker).copy()
        self.assertEqual(copied.alias_process, "directory")
        self.assertEqual(copied.file_ids.content, CONTENT)

    def test_content_is_replaced(self):
        """The size and the checksum follow; nobody fills them in."""
        for user in (self.maker, self.manager):
            dms_file = self.file.with_user(user)
            for name in ("size", "checksum", "content_file", "content_binary"):
                value = 1 if name == "size" else base64.b64encode(b"typed")
                self.refused(lambda f=dms_file, n=name, v=value: f.write({n: v}), name)
            before = dms_file.checksum
            dms_file.content = base64.b64encode(f"new of {user.login}".encode())
            self.env.flush_all()
            self.env.invalidate_all()
            self.assertEqual(dms_file.size, len(f"new of {user.login}"))
            self.assertNotEqual(dms_file.checksum, before)

    def test_content_of_a_file_one_only_reads(self):
        readers = self.env["dms.access.group"].create(
            {"name": "Readers", "explicit_user_ids": [Command.set(self.maker.ids)]}
        )
        folder = self.Directory.create(
            {
                "name": "Rules",
                "parent_id": self.folder("company").id,
                "inherit_group_ids": False,
                "group_ids": [Command.set(readers.ids)],
            }
        )
        dms_file = self.File.create(
            {"name": "rules.txt", "directory_id": folder.id, "content": CONTENT}
        ).with_user(self.maker)
        self.assertEqual(dms_file.name, "rules.txt")
        self.refused(lambda: dms_file.write({"content": base64.b64encode(b"x")}))
        self.assertEqual(dms_file.content, CONTENT)

    def test_locked_in_ones_own_name(self):
        dms_file = self.file.with_user(self.maker)
        for user in (self.manager, self.env.ref("base.user_admin")):
            self.refused(lambda u=user: dms_file.write({"locked_by": u.id}))
            values = {"name": "b.txt", "directory_id": self.top.id, "content": CONTENT}
            values["locked_by"] = user.id
            self.refused(lambda v=values: dms_file.create(v))
        dms_file.lock()
        self.assertEqual(dms_file.locked_by, self.maker)
        self.assertFalse(dms_file.copy().locked_by)
        dms_file.unlock()
        self.assertFalse(dms_file.locked_by)

    def test_a_lock_of_someone_who_left(self):
        """A manager who may change the file opens the lock; nobody else does."""
        self.file.with_user(self.maker).lock()
        other = self.user("fi_other", "base.group_user,dms.group_dms_user")
        self.maker.active = False
        self.env.invalidate_all()
        self.refused(self.file.with_user(other).unlock)
        dms_file = self.file.with_user(self.manager)
        self.refused(lambda: dms_file.write({"name": "mine.txt"}))
        dms_file.unlock()
        self.assertFalse(self.file.locked_by)
        dms_file.name = "mine.txt"

    def test_a_lock_in_a_folder_the_manager_only_reads(self):
        self.file.with_user(self.maker).lock()
        readers = self.env["dms.access.group"].create(
            {"name": "Look", "explicit_user_ids": [Command.set(self.manager.ids)]}
        )
        self.top.sudo().write(
            {"inherit_group_ids": False, "group_ids": [Command.set(readers.ids)]}
        )
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual(self.file.with_user(self.manager).name, self.file.name)
        self.refused(self.file.with_user(self.manager).unlock)
        self.assertEqual(self.file.sudo().locked_by, self.maker)

    def test_what_a_user_fills_in(self):
        folder = self.top.with_user(self.maker)
        labels = {
            "category_id": self.category.id,
            "tag_ids": [Command.set(self.tag.ids)],
            "color": 3,
        }
        folder.write(dict(labels, name="Plans 3", code="P3", starred=True))
        self.assertTrue(folder.starred)
        folder.write({"pan_owner_id": self.manager.id})
        self.file.with_user(self.maker).write(
            dict(
                labels,
                name="plan 3.txt",
                pan_owner_id=self.manager.id,
                pan_partner_id=self.env.company.partner_id.id,
                pan_record_ref=f"res.partner,{self.env.company.partner_id.id}",
            )
        )
        category = self.category.with_user(self.maker)
        below = category.create({"name": "Below", "parent_id": category.id})
        self.assertEqual(below.complete_name, "Drawings / Below")
        self.tag.with_user(self.maker).write({"name": "Later", "color": 2})

    def test_a_field_the_customer_made(self):
        name = "alias_process"
        self.assertTrue(self.top._pan_for_managers(name))
        with patch.object(self.top._fields[name], "manual", True):
            self.assertFalse(self.top._pan_for_managers(name))

    def test_a_size_that_is_not_a_whole_number(self):
        Parameter = self.env["ir.config_parameter"]
        for value in ("25 MB", "0.01"):
            Parameter.set_param("dms.binary_max_size", value)
            with self.assertLogs("odoo.addons.pan_documents", "WARNING") as logs:
                self.assertEqual(self.File._get_binary_max_size(), 25)
                customer = self.company(f"Customer {value}")
                customer.message_post(body="x", attachments=[("a.txt", b"a")])
            self.assertIn("dms.binary_max_size", logs.output[0])
            self.assertEqual(
                self.folder_of(customer).file_ids.mapped("name"), ["a.txt"]
            )
        Parameter.set_param("dms.binary_max_size", "7")
        self.assertEqual(self.File._get_binary_max_size(), 7)
