# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""What follows from the folder is not filled in, and a form names only folders
its user can open."""

import base64

from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import TransactionCase, tagged

from ..models.base import Base
from .common import DocumentsCase

CONTENT = base64.b64encode(b"plan")


@tagged("post_install", "-at_install")
class TestOnEveryModel(TransactionCase):
    def test_nobody_takes_our_names(self):
        """What we add to every model is ours on every model. Another app with a method of the same name gets our
        calls, or we get theirs."""
        ours = [
            name
            for name in vars(Base)
            if "pan_" in name and callable(getattr(Base, name))
        ]
        self.assertIn("action_pan_documents", ours)
        for model_name, model in self.env.items():
            for name in ours:
                owner = next(c for c in type(model).__mro__ if name in vars(c))
                with self.subTest(model=model_name, method=name):
                    self.assertIn(".pan_documents", owner.__module__)


class TestFollows(DocumentsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        groups = "base.group_user,dms.group_dms_user"
        cls.maker = cls.user(cls, "fo_maker", groups)
        cls.manager = cls.user(cls, "fo_manager", "dms.group_dms_manager")
        cls.top = cls.Directory.with_user(cls.maker).create(
            {"name": "Plans", "parent_id": cls.folder(cls, "company").id}
        )
        cls.file = cls.File.with_user(cls.maker).create(
            {"name": "plan.txt", "directory_id": cls.top.id, "content": CONTENT}
        )
        pay = cls.env["dms.access.group"].create({"name": "Pay"})
        cls.closed = cls.Directory.create(
            {
                "name": "Payroll",
                "parent_id": cls.folder(cls, "company").id,
                "inherit_group_ids": False,
                "group_ids": [Command.set(pay.ids)],
            }
        )
        cls.values = {
            "dms.directory": {
                "storage_id_inherit_access_from_parent_record": True,
                "company_id": cls.env.company.id,
                "is_hidden": True,
                "complete_name": "Elsewhere",
                "parent_path": "1/",
                "root_directory_id": cls.closed.id,
                "access_token": "mine",
            },
            "dms.file": {
                "res_model": "res.partner",
                "res_id": cls.env.company.partner_id.id,
                "company_id": cls.env.company.id,
                "storage_id": cls.env["dms.storage"]
                .search([("pan_role", "=", "records")])
                .id,
                "is_hidden": True,
                "mimetype": "text/html",
                "access_token": "mine",
            },
        }
        cls.env.flush_all()

    def new(self, model, number):
        if model == "dms.directory":
            return {"name": f"New {number}", "parent_id": self.top.id}
        name = f"new {number}.txt"
        return {"name": name, "directory_id": self.top.id, "content": CONTENT}

    def refused(self, way):
        with self.assertRaises(AccessError), self.env.cr.savepoint() as savepoint:
            way()
            self.env.flush_all()
            # Let through: nothing of it stays for the next one.
            savepoint.rollback()
            self.env.invalidate_all()

    def test_not_written(self):
        for user in (self.maker, self.manager):
            for record in (self.top, self.file):
                record = record.with_user(user)
                for name, value in self.values[record._name].items():
                    with self.subTest(user=user.login, model=record._name, name=name):
                        self.refused(lambda r=record, v={name: value}: r.write(v))

    def test_not_given_to_a_new_one(self):
        for model, values in self.values.items():
            Model = self.env[model].with_user(self.maker)
            for number, (name, value) in enumerate(values.items()):
                new = self.new(model, number)
                with self.subTest(model=model, name=name):
                    self.refused(lambda M=Model, v=new | {name: value}: M.create(v))

    def test_not_given_to_one_made_along(self):
        inside = dict(self.new("dms.file", 1), company_id=self.env.company.id)
        del inside["directory_id"]
        new = self.new("dms.directory", 1) | {"file_ids": [Command.create(inside)]}
        self.refused(lambda: self.Directory.with_user(self.maker).create(new))

    def test_not_by_default(self):
        for model, values in self.values.items():
            context = {f"default_{name}": value for name, value in values.items()}
            Model = self.env[model].with_user(self.maker)
            plain = Model.create(self.new(model, "plain"))
            for name, value in values.items():
                self.env["ir.default"].set(model, name, value, user_id=self.maker.id)
            made = Model.with_context(**context).create(self.new(model, "made"))
            for name in values:
                if name not in ("complete_name", "parent_path"):
                    self.assertEqual(
                        made.sudo()[name], plain.sudo()[name], (model, name)
                    )
            self.assertFalse(made.sudo().access_token)

    def test_the_same_value_is_no_change(self):
        for record in (self.top, self.file):
            record.write(
                {
                    name: record._fields[name].convert_to_write(
                        record.sudo()[name], record
                    )
                    for name in self.values[record._name]
                    if record._has_field_access(record._fields[name], "write")
                }
            )

    def test_daily_work(self):
        copy = self.file.copy()
        self.assertEqual(copy.content, CONTENT)
        self.top.copy({"name": "Plans again"})
        self.file.content = base64.b64encode(b"new")
        self.file.with_user(self.manager).action_migrate()
        self.assertEqual(self.file.size, 3)
        fields = ["name", "directory_id/.id", "content"]
        row = ["import.txt", str(self.top.id), CONTENT.decode()]
        res = self.File.with_user(self.maker).load(fields, [row])
        self.assertTrue(res["ids"], res["messages"])

    def test_a_form_names_an_open_folder(self):
        spec = {"complete_name": {}, "path_names": {}, "name": {}}
        typed = {
            "dms.directory": {"name": "x", "parent_id": self.closed.id},
            "dms.file": {"name": "x", "directory_id": self.closed.id},
        }
        for model, values in typed.items():
            Model = self.env[model].with_user(self.maker)
            fields = {name: {} for name in spec if name in Model._fields}
            for names in ([], list(values)):
                self.refused(
                    lambda M=Model, v=values, n=names, f=fields: M.onchange(
                        dict(v), n, f
                    )
                )
            above = Model._directory_field
            context = {f"default_{above}": self.closed.id}
            got = Model.with_context(**context).onchange({}, [], fields | {above: {}})
            self.assertNotIn("Payroll", str(got))
            self.assertFalse(Model.with_context(**context).default_get([above])[above])
        tag = self.env["dms.tag"].with_user(self.maker)
        inside = [Command.create(typed["dms.directory"])]
        below = {"directory_ids": {"fields": {"complete_name": {}}}}
        self.refused(
            lambda: tag.onchange({"directory_ids": inside}, ["directory_ids"], below)
        )

    def test_a_form_of_what_is_in_a_closed_folder(self):
        """Saved below a closed folder, and open itself."""
        inside = self.Directory.create(
            {
                "name": "Open",
                "parent_id": self.closed.id,
                "group_ids": [Command.set(self.top.sudo().complete_group_ids.ids)],
            }
        )
        inside.with_user(self.maker).onchange(
            {"parent_id": self.closed.id, "name": "Other"}, ["name"], {"name": {}}
        )

    def test_no_copy_into_a_closed_folder(self):
        into = {"directory_id": self.closed.id}
        self.refused(lambda: self.file.copy_data(into))
        self.refused(lambda: self.top.copy_data({"parent_id": self.closed.id}))
        context = {"default_parent_id": self.closed.id}
        Directory = self.Directory.with_user(self.maker).with_context(**context)
        with self.assertRaises(Exception), self.env.cr.savepoint():
            Directory.name_create("x")
            self.env.flush_all()

    def test_a_form_shows_no_path_of_a_closed_folder(self):
        """A form sends back what follows from the folder. That is worked out
        again, not read from what it sends."""
        other = self.env["res.company"].create({"name": "Second Company"})
        away = self.Directory.create(
            {
                "name": "Payroll abroad",
                "parent_id": self.folder("company").id,
                "pan_company_id": other.id,
            }
        )
        spec = {"root_directory_id": {"fields": {"display_name": {}}}}
        spec |= {"complete_name": {}, "name": {}, "path_names": {}}
        for closed in (self.closed, away):
            for model in ("dms.directory", "dms.file"):
                Model = self.env[model].with_user(self.maker)
                fields = {n: s for n, s in spec.items() if n in Model._fields}
                typed = {"name": "x", "root_directory_id": closed.id}
                for names in (["name"], ["root_directory_id"], list(typed), []):
                    got = Model.onchange(dict(typed), names, fields)
                    self.assertNotIn("Payroll", str(got), (model, names))
        tag = self.env["dms.tag"].with_user(self.maker)
        got = tag.onchange(
            {"file_ids": [Command.create(dict(typed))]},
            ["file_ids"],
            {"file_ids": {"fields": {"root_directory_id": spec["root_directory_id"]}}},
        )
        self.assertNotIn("Payroll", str(got))

    def test_a_form_names_only_what_one_can_read(self):
        """Also in the other fields of a folder or file."""
        hidden = self.File.create(
            {"name": "pay.txt", "directory_id": self.closed.id, "content": CONTENT}
        )
        category = self.env["dms.category"].with_user(self.maker)
        spec = {"file_ids": {"fields": {"display_name": {}}}}
        self.refused(
            lambda: category.onchange(
                {"file_ids": [Command.link(hidden.id)]}, ["file_ids"], spec
            )
        )
        File = self.File.with_user(self.maker)
        reference = {"pan_record_ref": f"dms.file,{hidden.id}"}
        self.refused(
            lambda: File.onchange(
                reference, ["pan_record_ref"], {"pan_record_ref": {"fields": {}}}
            )
        )

    def test_tags_of_the_files_one_can_open(self):
        category = self.env["dms.category"].create({"name": "Kinds"})
        tags = self.env["dms.tag"].create(
            [{"name": n, "category_id": category.id} for n in ("Drawing", "Dismissal")]
        )
        self.file.sudo().tag_ids = tags[0]
        self.File.create(
            {
                "name": "letter.txt",
                "directory_id": self.closed.id,
                "content": CONTENT,
                "tag_ids": [Command.set(tags[1].ids)],
            }
        )
        self.env.flush_all()
        File = self.File.with_user(self.maker)
        got = File.search_panel_select_multi_range("tag_ids")
        got = [one for one in got if one["group_id"] == category.id]
        self.assertEqual(
            got,
            [
                {
                    "id": tags[0].id,
                    "name": "Drawing",
                    "group_id": category.id,
                    "group_name": "Kinds",
                    "count": 1,
                }
            ],
        )
        inside = [["directory_id", "=", self.top.id]]
        got = File.search_panel_select_multi_range("tag_ids", category_domain=inside)
        self.assertEqual([one["name"] for one in got], ["Drawing"])
        got = File.search_panel_select_multi_range("category_id")
        self.assertNotIn("Kinds", str(got))
