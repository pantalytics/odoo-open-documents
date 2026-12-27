# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Move, Duplicate and Create shortcut: choose a folder, for files and for folders."""

from odoo import api, fields, models
from odoo.exceptions import UserError

from .dms_file import numbered_name

MODELS = ("dms.file", "dms.directory")


class WizardDmsFileMove(models.TransientModel):
    _inherit = "wizard.dms.file.move"

    pan_action = fields.Selection(
        [
            ("move", "Move"),
            ("duplicate", "Duplicate"),
            ("shortcut", "Create Shortcut"),
        ],
        default="move",
        required=True,
        readonly=True,
    )

    def process(self):
        """As the user: dms and our checks say what they may do."""
        self.ensure_one()
        context = self.env.context
        model = context.get("active_model")
        ids = context.get("active_ids") or []
        if model not in MODELS or not ids:
            raise UserError(self.env._("Choose a file or a folder first."))
        folder = self.directory_id
        folder.check_access("read")
        items = self.env[model].browse(ids).exists()
        if self.pan_action == "shortcut":
            if model != "dms.file":
                raise UserError(self.env._("A shortcut points to a file."))
            items._pan_make_shortcuts(folder)
        elif self.pan_action == "duplicate":
            above = "parent_id" if model == "dms.directory" else "directory_id"
            for item in items:
                values = {above: folder.id}
                if model == "dms.directory":
                    values["is_root_directory"] = False
                item.copy(values)
        elif model == "dms.directory":
            items.write({"parent_id": folder.id, "is_root_directory": False})
        else:
            items._pan_move_to(folder)
        return {"type": "ir.actions.act_window_close"}


class DmsSecurityMixin(models.AbstractModel):
    _inherit = "dms.security.mixin"

    def _pan_choose_folder(self, action, name):
        """Read access here: what `process` does is checked there."""
        self.check_access("read")
        folder = False
        if len(self) == 1 and action == "duplicate":
            folder = self.sudo()[self._directory_field].id
        return {
            "type": "ir.actions.act_window",
            "name": name,
            "res_model": "wizard.dms.file.move",
            "views": [(self.env.ref("pan_documents.wizard_folder_form").id, "form")],
            "target": "new",
            "context": {
                "active_model": self._name,
                "active_ids": self.ids,
                "active_id": self.ids[0] if self else False,
                "default_pan_action": action,
                "default_directory_id": folder,
            },
        }

    def action_pan_move(self):
        return self._pan_choose_folder("move", self.env._("Move"))

    def action_pan_duplicate(self):
        return self._pan_choose_folder("duplicate", self.env._("Duplicate"))

    def action_pan_rename(self):
        self.ensure_one()
        self.check_access("write")
        view = f"pan_documents.view_{self._table}_rename"
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Rename"),
            "res_model": self._name,
            "res_id": self.id,
            "views": [(self.env.ref(view).id, "form")],
            "target": "new",
        }


class DmsFile(models.Model):
    _inherit = "dms.file"

    def action_pan_shortcut(self):
        return self._pan_choose_folder("shortcut", self.env._("Create Shortcut"))

    @api.model
    def action_wizard_dms_file_move(self):
        """The Move of dms, also between folders with another root."""
        return self.browse(self.env.context.get("active_ids")).action_pan_move()

    def _pan_move_to(self, folder):
        """A file whose name is taken there gets a number, as an upload does."""
        there = folder.sudo().file_ids
        taken = set(there.mapped("name"))
        for dms_file in self - there.sudo(self.env.su):
            values = {"directory_id": folder.id}
            name = numbered_name(dms_file.name, taken)
            if name != dms_file.name:
                values["name"] = name
            taken.add(name)
            dms_file.write(values)
