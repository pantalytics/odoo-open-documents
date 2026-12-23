# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models
from odoo.exceptions import AccessError, UserError

from .pan_documents_setup import RECORD_FOLDERS


class Base(models.AbstractModel):
    _inherit = "base"

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        # Sales and Project are not dependencies, so their records are met
        # here rather than on their own models. A record made by a portal or
        # public user (a website cart, a signup) gets no folder up front:
        # dms makes one with its first file, the Documents button too.
        if (
            self._name in RECORD_FOLDERS
            and not self.env.context.get("pan_documents_no_folder")
            and not self.env.user.share
        ):
            self.env["pan.documents.setup"]._pan_folders_for(records)
        return records

    def write(self, vals):
        spec = RECORD_FOLDERS.get(self._name)
        if not spec or self.env.context.get("pan_documents_no_folder"):
            return super().write(vals)
        res = super().write(vals)
        Setup = self.env["pan.documents.setup"]
        if spec.get("trigger", set()) & set(vals):
            # A quotation gets its folder when it is confirmed.
            Setup._pan_folders_for(self)
        if spec["names"] & set(vals):
            Setup._pan_rename_folders(self)
        return res

    @api.model
    def _pan_check_typed(self, values, now=None):
        """A form can name only folders its user can open, or the one it had."""
        for name, value in values.items():
            field = self._fields.get(name)
            if not field or not value:
                continue
            if field.type in ("one2many", "many2many"):
                Model = self.env[field.comodel_name]
                for command in value if isinstance(value, (list, tuple)) else ():
                    if (
                        isinstance(command, (list, tuple))
                        and len(command) == 3
                        and isinstance(command[2], dict)
                    ):
                        line = command[1] if isinstance(command[1], int) else False
                        Model._pan_check_typed(command[2], Model.browse(line or []))
            elif (
                field.type == "many2one"
                and field.comodel_name == "dms.directory"
                and name != "root_directory_id"
            ):
                if isinstance(value, dict):
                    value = value.get("id")
                elif isinstance(value, (list, tuple)):
                    value = value[0]
                folder = self.env["dms.directory"].browse(value or []).exists()
                if not now or now.sudo()[name] != folder.sudo():
                    folder.check_access("read")

    def onchange(self, values, field_names, fields_spec):
        if not self.env.su:
            self._pan_check_typed(values, self)
        return super().onchange(values, field_names, fields_spec)

    def action_pan_documents(self):
        """The Documents button: the record's files, its folder ready."""
        self.ensure_one()
        if self._name not in RECORD_FOLDERS:
            raise UserError(self.env._("Documents has no folder for this record."))
        if self.env.user.share:
            raise AccessError(self.env._("Documents is for internal users."))
        self.check_access("read")
        Setup = self.env["pan.documents.setup"]
        if not Setup._pan_folder_of(self):
            Setup._pan_one_at_a_time(self)
        folder = Setup._pan_folders_for(self, force=True)
        if not folder:
            raise UserError(
                self.env._("The folder these records had in Documents was deleted.")
            )
        Setup._pan_file_attachments(self, folder)
        action = self.env["ir.actions.act_window"]._for_xml_id("dms.action_dms_file")
        action["display_name"] = self.env._("Documents")
        action["domain"] = [("directory_id", "in", folder.ids)]
        action["context"] = {
            "default_directory_id": folder[:1].id,
            "searchpanel_default_directory_id": folder[:1].id,
        }
        return action
