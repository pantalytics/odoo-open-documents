# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The name of a file or folder one cannot open is in no window and no list."""

import json
from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.fields import Command

from .test_share import ShareCase

NAME = {"fields": {"display_name": {}}}


class TestClosedNames(ShareCase):
    def assertNoName(self, answer, *names):
        for name in names or ("Secret", "Team"):
            self.assertNotIn(name, json.dumps(answer, default=str))

    def refused(self, window, name, closed):
        """Typed: refused, without its name."""
        with self.assertRaises(AccessError) as caught:
            window.onchange({name: closed}, [name], {name: NAME})
        self.assertNotIn("Secret", str(caught.exception))

    def windows(self):
        """(a window as somebody who opens nothing of these, field, closed id)"""
        closed, dms_file = self.secret.id, self.files[self.secret].id
        env = self.env(user=self.other)
        mine = env["dms.file"].create(
            {"name": "mine.txt", "directory_id": self.folder("company").id}
        )
        share = env["pan.documents.share"].with_context(
            active_model="dms.file", active_id=mine.id
        )
        return [
            (share, "directory_id", closed),
            (share, "file_id", dms_file),
            (env["pan.documents.add"], "directory_id", closed),
            (env["wizard.dms.file.move"], "directory_id", closed),
        ]

    def test_a_window_takes_nothing_closed(self):
        for window, name, closed in self.windows():
            with self.subTest(window=window._name, field=name):
                more = {"link_access": "view"} if "link_access" in window else {}
                with self.assertRaises(AccessError):
                    window.create({name: closed, **more})
                if "link_access" in window:
                    with self.assertRaises(AccessError):
                        window.create(more).write({name: closed})
        task = self.env["pan.documents.create.task"].with_user(self.other)
        with self.assertRaises(AccessError):
            task.create({"file_ids": [Command.set(self.files[self.secret].ids)]})

    def test_a_window_fills_in_nothing_closed(self):
        for window, name, closed in self.windows():
            with self.subTest(window=window._name, field=name):
                self.refused(window, name, closed)
                window = window.with_context(**{f"default_{name}": closed})
                values = window.onchange({}, [], {name: NAME})["value"]
                self.assertNoName(values)
                self.assertNotEqual((values[name] or {}).get("id"), closed)

    def test_nor_do_the_others(self):
        closed = self.files[self.secret].id
        for model, name, value in (
            ("pan.documents.request", "directory_id", self.secret.id),
            ("pan.documents.request", "file_id", closed),
            ("pan.documents.access", "file_id", closed),
            ("dms.file", "pan_shortcut_id", closed),
            ("dms.file", "directory_id", self.secret.id),
        ):
            Model = self.env[model].with_user(self.other)
            with self.subTest(model=model, field=name):
                spec = {name: NAME}
                self.refused(Model, name, value)
                Model = Model.with_context(**{f"default_{name}": value})
                self.assertNoName(Model.onchange({}, [], spec))

    def test_a_shared_file_does_not_say_where_it_is(self):
        dms_file = self.files[self.sub]
        dms_file.name = "plan.txt"
        self.share(dms_file, self.other)
        mine = dms_file.with_user(self.other)
        names = ["directory_id", "root_directory_id", "path_names", "path_json"]
        self.assertNoName(mine.read(names), "Sub", "Team")
        self.assertNoName(mine.search_read([], names), "Sub", "Team")
        self.assertNoName(
            mine.web_read({"directory_id": NAME, "root_directory_id": NAME}),
            "Sub",
            "Team",
        )
        groups = mine.formatted_read_group([], ["directory_id"], ["__count"])
        self.assertNoName(groups, "Sub", "Team")
        with self.assertRaises(AccessError):
            mine._export_rows([["directory_id"]])
        self.assertEqual(mine.directory_id.id, self.sub.id)

    def test_a_shared_folder_does_not_say_what_is_above(self):
        deep = self.Directory.create({"name": "Deep", "parent_id": self.sub.id})
        inside = self.File.create({"name": "in.txt", "directory_id": deep.id})
        self.share(self.sub, self.other)
        mine = deep.with_user(self.other)
        row = mine.read(["display_name", "complete_name", "parent_id"])[0]
        self.assertNoName(row)
        # Its own display name: the field is asked for by the user.
        self.assertEqual(row["complete_name"], "Sub / Deep")
        self.assertEqual(row["parent_id"][1], "Sub")
        self.assertEqual(mine.name_search("Deep")[0][1], "Sub / Deep")
        self.assertEqual(mine._export_rows([["parent_id"]]), [["Sub"]])
        path = inside.with_user(self.other).path_names
        self.assertEqual(path, "Sub/Deep/in.txt")
        short = mine.with_context(directory_short_name=True)
        self.assertEqual(short.read(["parent_id"])[0]["parent_id"][1], "Sub")

    def test_what_odoo_mails_and_groups(self):
        """A note, an activity and a group name the folder, not those above it."""
        self.share(self.sub, self.other)
        name = self.top.name
        note = self.sub.sudo().message_post(
            body="Have a look", partner_ids=self.other.partner_id.ids
        )
        self.assertEqual(note.record_name, self.sub.name)
        todo = self.sub.sudo().activity_schedule(
            "mail.mail_activity_data_todo", user_id=self.other.id
        )
        self.assertNotIn(name, todo.res_name)
        folders = self.env["dms.directory"].with_user(self.other)
        self.assertFalse(
            folders.fields_get(["complete_name"])["complete_name"]["groupable"]
        )
        for groups, totals in (
            (["complete_name"], ["__count"]),
            ([], ["complete_name:max"]),
            (["parent_id.complete_name"], ["__count"]),
        ):
            with self.assertRaises(AccessError):
                folders.formatted_read_group([("id", "=", self.sub.id)], groups, totals)
        with self.assertRaises(AccessError):
            self.env["dms.file"].with_user(self.other).formatted_read_group(
                [], ["directory_id.complete_name"], ["__count"]
            )

    def test_who_can_open_it_reads_the_name(self):
        name = self.top.complete_name
        mine = self.file.with_user(self.editor)
        self.assertEqual(mine.read(["directory_id"])[0]["directory_id"][1], name)
        self.assertEqual(
            self.top.with_user(self.editor).name_search("Team")[0][1], name
        )
        # The code, for a mail or a note, has the name without the folders above it.
        self.assertEqual(self.top.with_user(self.other).sudo().display_name, "Team")

    def test_the_error_of_debug_mode(self):
        """Odoo names the records in it."""
        User = type(self.env.user)
        with patch.object(User, "has_group", lambda user, group: True):
            for one in (self.secret, self.files[self.secret]):
                with self.assertRaises(AccessError) as caught:
                    one.with_user(self.other).check_access("read")
                self.assertIn("Blame", str(caught.exception))
                self.assertNotIn("Secret", str(caught.exception))

    def test_a_request_about_a_record_one_cannot_open(self):
        self.require("hr.employee", "Employees")
        employee = self.env["hr.employee"].create({"name": "Jane Doe"})
        app = self.env["pan.documents.app"].search([("model", "=", "hr.employee")])
        app.enabled = True
        Request = self.env["pan.documents.request"].with_user(self.other)
        values = {"res_model": "hr.employee", "res_id": employee.id}
        answer = Request.onchange(values, list(values), {"record_ref": NAME})
        self.assertNoName(answer, "Jane")
