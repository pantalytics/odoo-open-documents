# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Two people at once, an old window, an old link: what a hasty user meets."""

import json
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import HttpCase, tagged

from .test_share import ShareCase


class TestOldShareDialog(ShareCase):
    def opened(self, target):
        """What the screen has once the dialog is open."""
        model = self.env["pan.documents.share"].with_user(self.editor)
        model = model.with_context(active_model=target._name, active_id=target.id)
        return model, model.default_get(list(model._fields))

    def save(self, opened, **changes):
        model, values = opened
        return model.create(dict(values, **changes)).action_share()

    def test_only_what_is_changed_is_written(self):
        for target in (self.file, self.sub):
            opened = self.opened(target)
            changes = {"link": True, "password": "secret"}
            if target == self.file:
                changes["internal"] = "view"
            target.with_user(self.editor)._pan_set_general(**changes)
            token = target.access_token
            self.assertTrue(token)
            person = [Command.set(self.other.partner_id.ids)]
            self.save(opened, partner_ids=person, notify=False)
            self.assertEqual(target.pan_access_ids.partner_id, self.other.partner_id)
            self.assertEqual(target.access_token, token)
            internal = target.pan_internal_access or None
            self.assertEqual(internal, changes.get("internal"))
            self.assertTrue(target.pan_link_password)

    def test_what_was_closed_stays_closed(self):
        editor = self.file.with_user(self.editor)
        editor._pan_set_general(internal="view", link=True)
        opened = self.opened(self.file)
        editor._pan_set_general(internal=False, link=False)
        self.save(opened)
        self.assertFalse(self.file.access_token or self.file.pan_internal_access)
        self.save(opened, link_until=fields.Date.today() + timedelta(days=3))
        self.assertFalse(self.file.access_token)

    def test_what_is_changed_is_written(self):
        opened = self.opened(self.file)
        self.assertEqual(json.loads(opened[1]["opened_with"])["link_access"], "none")
        self.save(opened, link_access="view", internal_access="edit")
        self.assertTrue(self.file.access_token)
        self.assertEqual(self.file.pan_internal_access, "edit")
        with self.assertRaisesRegex(UserError, "Type a password"):
            self.save(self.opened(self.file), has_password=True)
        self.save(self.opened(self.file), has_password=True, link_password="x")
        self.assertTrue(self.file.pan_link_password)
        self.save(self.opened(self.file), has_password=False)
        self.assertFalse(self.file.pan_link_password)
        self.save(self.opened(self.file), link_access="none", internal_access=False)
        self.assertFalse(self.file.access_token or self.file.pan_internal_access)

    def test_a_row_that_was_removed_since(self):
        self.share(self.file, self.other)
        stays = self.share(self.file, self.portal)
        opened = self.opened(self.file)
        gone = self.file.pan_access_ids - stays
        rows = [
            Command.link(gone.id),
            Command.link(stays.id),
            Command.update(gone.id, {"role": "edit"}),
        ]
        gone.unlink()
        self.save(opened, access_ids=rows)
        self.save(opened)
        self.assertEqual(self.file.pan_access_ids, stays)
        model, values = opened
        model.onchange(dict(values, access_ids=rows), ["role"], {"role": {}})

    def test_an_end_date_in_the_past(self):
        yesterday = fields.Date.today() - timedelta(days=2)
        person = {"partner_ids": [Command.set(self.other.partner_id.ids)]}
        for changes in (
            {"link_access": "view", "link_until": yesterday},
            dict(person, expiration_date=yesterday),
        ):
            with self.assertRaisesRegex(UserError, "in the past"):
                self.save(self.opened(self.file), **changes)
        row = self.share(self.file, self.other)
        with self.assertRaisesRegex(UserError, "in the past"):
            row.with_user(self.editor).expiration_date = "2020-01-01"
        with self.assertRaisesRegex(UserError, "in the past"):
            self.file.with_user(self.editor).pan_link_until = yesterday
        self.save(self.opened(self.file), link_access="view", link_until="2999-01-01")
        # One that ended by itself is no reason to refuse something else.
        self.file.pan_link_until = yesterday
        self.save(self.opened(self.file), internal_access="view")
        self.assertEqual(self.file.pan_internal_access, "view")

    def test_not_with_oneself(self):
        with self.assertRaisesRegex(UserError, "already"):
            self.save(
                self.opened(self.file),
                partner_ids=[Command.set(self.editor.partner_id.ids)],
            )

    def test_names_of_the_actions_in_dutch(self):
        """They are made by the setup, not by a data file."""
        self.env["res.lang"]._activate_lang("nl_NL")
        self.env["ir.module.module"]._load_module_terms(["pan_documents"], ["nl_NL"])
        for name, dutch in (
            ("task", "Taak maken"),
            ("lead", "Lead maken"),
            ("product", "Product maken"),
        ):
            action = self.env.ref(f"pan_documents.action_create_{name}", False)
            if action:
                self.assertEqual(action.with_context(lang="nl_NL").name, dutch)

    def test_migrate_is_for_managers_and_not_for_a_folder(self):
        migrate = self.env.ref("dms.action_dms_attachment_migrate")
        lines = self.env["pan.documents.action"]
        lines.create({"action_id": migrate.id})
        lines._pan_sync()
        self.assertFalse(lines.search([("action_id", "=", migrate.id)]))
        for user, there in ((self.editor, False), (self.manager, True)):
            bound = self.env["ir.actions.actions"].with_user(user)
            bound = bound.get_bindings("dms.file")["action"]
            self.assertEqual(migrate.id in [one["id"] for one in bound], there)

    def test_who_may_ask_for_a_document(self):
        actions = self.env["ir.actions.actions"]
        names = lambda user: [  # noqa: E731
            one["name"]
            for one in actions.with_user(user).get_bindings("res.partner")["action"]
        ]
        self.assertNotIn("Request Document", names(self.viewer))
        self.viewer.group_ids += self.env.ref("base.group_partner_manager")
        self.assertIn("Request Document", names(self.viewer))
        for one in actions.with_user(self.viewer).get_bindings("dms.directory")[
            "action"
        ]:
            if one["name"] == "Request Document":
                self.assertEqual(one["pan_needs"], "pan_may_add")


@tagged("post_install", "-at_install")
class TestEndedLink(ShareCase, HttpCase):
    def test_one_page_for_every_link_that_opens_nothing(self):
        self.sub.with_user(self.editor)._pan_set_general(link=True)
        token = self.sub.access_token
        file = self.files[self.sub]
        never = self.Directory.search([], order="id desc", limit=1).id + 1000
        paths = [
            f"/my/dms/directory/{self.sub.id}",
            f"/my/dms/directory/{self.sub.id}/zip",
            f"/my/dms/file/{file.id}/download",
            f"/my/dms/directory/{self.top.id}",
            f"/my/dms/directory/{never}",
            f"/my/dms/directory/{never}/zip",
            f"/my/dms/file/{never + 100000}/download",
        ]
        self.env.flush_all()
        self.assertIn("Sub.txt", self.url_open(f"{paths[0]}?access_token={token}").text)
        self.sub.pan_link_until = fields.Date.today() - timedelta(days=2)
        self.env.flush_all()
        for key in (token, "wrong"):
            for path in paths:
                got = self.url_open(f"{path}?access_token={key}")
                self.assertEqual(got.status_code, 404, path)
                self.assertIn("This link has ended.", got.text, path)
                for name in ("dms.", "Sub.txt", "Team", "User types"):
                    self.assertNotIn(name, got.text.partition("<main")[2], path)
        for path in paths:
            got = self.url_open(path, allow_redirects=False)
            self.assertEqual(got.status_code, 303, path)
            self.assertTrue(got.headers["Location"].endswith("/my"), path)
        self.authenticate("sh_editor", "sh_editor")
        self.assertIn("Sub.txt", self.url_open(paths[0]).text)
