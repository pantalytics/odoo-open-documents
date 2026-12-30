# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import Command, api, models
from odoo.exceptions import AccessError, UserError

from .pan_documents_app import QUIET
from .pan_documents_setup import RECORD_FOLDERS


class Base(models.AbstractModel):
    _inherit = "base"

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        # Sales, Project and Field Service are not dependencies, so their records are met
        # here rather than on their own models. A record made by a portal or
        # public user (a website cart, a signup) gets no folder up front:
        # dms makes one with its first file, the Documents button too.
        if (
            self._name in RECORD_FOLDERS
            and not self.env.context.get("pan_documents_no_folder")
            and not self.env.user.share
            and self._name not in self.env["pan.documents.app"]._pan_on()["off"]
        ):
            self.env["pan.documents.setup"]._pan_folders_for(records)
        return records

    def write(self, vals):
        spec = RECORD_FOLDERS.get(self._name)
        if not spec or self.env.context.get("pan_documents_no_folder"):
            res = super().write(vals)
            if not spec and self.ids and not self._name.startswith(QUIET):
                self._pan_documents_follow(vals)
            return res
        res = super().write(vals)
        Setup = self.env["pan.documents.setup"]
        off = self.env["pan.documents.app"]._pan_on()["off"]
        if spec.get("trigger", set()) & set(vals) and self._name not in off:
            # A quotation gets its folder when it is confirmed.
            Setup._pan_folders_for(self)
        if spec["names"] & set(vals):
            Setup._pan_rename_folders(self)
        return res

    def _pan_documents_follow(self, vals):
        """The folder of a record of the other apps has its name, and the files of
        an entry are in the folder of its journal."""
        App = self.env["pan.documents.app"]
        on = App._pan_on()
        if self._name in on["names"] and on["names"][self._name] & set(vals):
            self.env["pan.documents.setup"]._pan_rename_folders(self)
        if on["moves"].get(self._name) in vals:
            App._pan_file_again(self)

    @api.model
    def _pan_check_typed(self, values, now=None):
        """A form can name only folders and files its user can open, or those
        it had. Everything a folder or file names is looked at. Gives the
        values without what is computed there: that follows by itself."""
        ours = self._name in ("dms.directory", "dms.file")
        kept = {}
        for name, value in values.items():
            field = self._fields.get(name)
            if ours and field and field.compute and self._pan_follows(name):
                continue
            kept[name] = value
            if not field or not value:
                continue
            theirs = field.comodel_name in ("dms.directory", "dms.file")
            if field.type in ("one2many", "many2many"):
                Model = self.env[field.comodel_name]
                commands, named = [], set()
                for command in value if isinstance(value, (list, tuple)) else ():
                    if not isinstance(command, (list, tuple)):
                        commands.append(command)
                        named.add(command if isinstance(command, int) else 0)
                        continue
                    kind, *rest = command
                    if kind in (Command.UPDATE, Command.LINK):
                        named.add(rest[0])
                    elif kind == Command.SET:
                        named.update(rest[1])
                    if len(rest) == 2 and isinstance(rest[1], dict):
                        line = rest[0] if isinstance(rest[0], int) else False
                        line = Model.browse(line or [])
                        command = (kind, rest[0], Model._pan_check_typed(rest[1], line))
                    commands.append(command)
                if theirs:
                    ids = {one for one in named if one and isinstance(one, int)}
                    ids -= set(now.sudo()[name].ids) if now else set()
                    Model.browse(ids).exists().check_access("read")
                kept[name] = commands
            elif field.type == "many2one" and (ours or theirs):
                if isinstance(value, dict):
                    value = value.get("id")
                elif isinstance(value, (list, tuple)):
                    value = value[0]
                one = self.env[field.comodel_name].browse(value or []).exists()
                if not now or now.sudo()[name] != one.sudo():
                    one.check_access("read")
            elif field.type == "reference" and ours and isinstance(value, str):
                model, _comma, number = value.partition(",")
                if model in self.env and number.isdigit():
                    one = self.env[model].browse(int(number)).exists()
                    if not now or now.sudo()[name] != one.sudo():
                        one.check_access("read")
        return kept

    def onchange(self, values, field_names, fields_spec):
        if not self.env.su:
            typed = self._pan_check_typed(values, self)
            names = [n for n in field_names if n in typed or n not in values]
            if field_names and not names:
                return {"value": {}}
            values, field_names = typed, names
        return super().onchange(values, field_names, fields_spec)

    def action_pan_documents(self):
        """The Documents button: the record's files, its folder ready."""
        self.ensure_one()
        App = self.env["pan.documents.app"]
        if self._name not in RECORD_FOLDERS and self._name not in App._pan_on()["take"]:
            raise UserError(self.env._("Documents has no folder for this record."))
        if self.env.user.share:
            raise AccessError(self.env._("Documents is for internal users."))
        self.check_access("read")
        if self._name not in RECORD_FOLDERS:
            return App._pan_open_files(self)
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
