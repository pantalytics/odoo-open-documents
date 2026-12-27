# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The name of a file or folder is for who can open it.

Odoo gives the name of what a record points to as superuser: who has a file by a
share would read the name of the folder it is in, and who fills in any id in a
window reads what it is called. So:

* what a user reads (`pan.documents.reader`) has only the names they may see. The
  code itself, for a mail or a note, does not go through there: a file has its name
  and a folder its own, without those above it;
* a window (`pan.documents.window`) takes no file or folder one cannot open. What
  is typed in a form is looked at in `base.onchange`.
"""

import json

from odoo import api, models
from odoo.exceptions import AccessError

READER = "pan_for_reader"
OURS = ("dms.file", "dms.directory")


class PanDocumentsReader(models.AbstractModel):
    _name = "pan.documents.reader"
    _description = "Points to files and folders"

    def _pan_for_reader(self):
        if self.env.su or self.env.context.get(READER):
            return self
        return self.with_context(**{READER: True})

    def _read_format(self, fnames, load="_classic_read"):
        return super(PanDocumentsReader, self._pan_for_reader())._read_format(
            fnames, load
        )

    @api.readonly
    def web_read(self, specification):
        return super(PanDocumentsReader, self._pan_for_reader()).web_read(specification)

    def onchange(self, values, field_names, fields_spec):
        return super(PanDocumentsReader, self._pan_for_reader()).onchange(
            values, field_names, fields_spec
        )

    @api.model
    @api.readonly
    def name_search(self, *args, **kwargs):
        return super(PanDocumentsReader, self._pan_for_reader()).name_search(
            *args, **kwargs
        )

    @api.model
    @api.readonly
    def web_name_search(self, *args, **kwargs):
        return super(PanDocumentsReader, self._pan_for_reader()).web_name_search(
            *args, **kwargs
        )

    @api.model
    @api.readonly
    def formatted_read_group(self, *args, **kwargs):
        return super(PanDocumentsReader, self._pan_for_reader()).formatted_read_group(
            *args, **kwargs
        )

    @api.model
    @api.readonly
    def formatted_read_grouping_sets(self, *args, **kwargs):
        return super(
            PanDocumentsReader, self._pan_for_reader()
        ).formatted_read_grouping_sets(*args, **kwargs)

    @api.model
    @api.readonly
    def read_group(self, *args, **kwargs):
        return super(PanDocumentsReader, self._pan_for_reader()).read_group(
            *args, **kwargs
        )

    def _export_rows(self, fields, **kwargs):
        return super(PanDocumentsReader, self._pan_for_reader())._export_rows(
            fields, **kwargs
        )


class DmsDirectory(models.Model):
    _name = "dms.directory"
    _inherit = ["dms.directory", "pan.documents.reader"]

    def _pan_open_path(self):
        """{folder: the folders from the top down to it, as far as this user can
        open them without a gap}. Nothing for a folder they cannot open."""
        real = self._origin.sudo()
        ids = {
            int(number)
            for folder in real
            for number in (folder.parent_path or "").split("/")
            if number
        }
        every = real.browse(ids | set(real.ids))
        opened = set(every.sudo(False)._filtered_access("read").ids)
        paths = {}
        for folder in real:
            path, above = real.browse(), folder
            while above and above.id in opened and above not in path:
                path = above + path
                above = above.parent_id
            paths[folder.id] = path
        return paths

    def _pan_shown_names(self, short=False):
        """{id: display name} of those that have another one for this user."""
        shown = {}
        for folder_id, path in self._pan_open_path().items():
            if not path:
                shown[folder_id] = self.env._("No access")
            elif path[0].parent_id and not short:
                shown[folder_id] = " / ".join(
                    f"[{one.code}] {one.name}" if one.code else one.name for one in path
                )
        return shown

    @api.depends("name", "code")
    @api.depends_context("uid", READER)
    def _compute_display_name(self):
        res = super()._compute_display_name()
        if self.env.context.get(READER):
            short = self.env.context.get("directory_short_name")
            shown = self._pan_shown_names(short)
            for folder in self.filtered(lambda f: f._origin.id in shown):
                folder.display_name = shown[folder._origin.id]
        else:
            # Odoo puts this in a mail, an activity or the note of a move, for people
            # who may not open the folders above it.
            for folder in self:
                code = folder.code
                folder.display_name = f"[{code}] {folder.name}" if code else folder.name
        return res

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        res = super().fields_get(allfields, attributes)
        if "groupable" in res.get("complete_name", {}):
            res["complete_name"]["groupable"] = False  # see _pan_no_path
        return res

    def _pan_no_path(self, spec):
        """The stored path names folders one cannot open: not to group or list by."""
        if spec.split(":")[0] == "complete_name" and not self.env.su:
            raise AccessError(self.env._("You cannot group by the path of a folder."))

    def _read_group_groupby(self, alias, groupby_spec, query):
        self._pan_no_path(groupby_spec)
        return super()._read_group_groupby(alias, groupby_spec, query)

    def _read_group_select(self, aggregate_spec, query):
        self._pan_no_path(aggregate_spec)
        return super()._read_group_select(aggregate_spec, query)

    def _read_format(self, fnames, load="_classic_read"):
        rows = super()._read_format(fnames, load)
        if "complete_name" in fnames and not self.env.su:
            shown = self._pan_shown_names()
            for row in rows:
                if row.get("id") in shown:
                    row["complete_name"] = shown[row["id"]]
        return rows


class DmsFile(models.Model):
    _name = "dms.file"
    _inherit = ["dms.file", "pan.documents.reader"]

    @api.depends_context("uid", READER)
    def _compute_display_name(self):
        res = super()._compute_display_name()
        if self.env.context.get(READER):
            real = self._origin.sudo(False)
            closed = set((real - real._filtered_access("read")).ids)
            for one in self.filtered(lambda f: f._origin.id in closed):
                one.display_name = self.env._("No access")
        return res

    @api.depends_context("uid")
    def _compute_path(self):
        """The folders one can open, from the last that is closed on: who has a file
        or a folder by a share is not told where it is."""
        res = super()._compute_path()
        paths = self.directory_id.sudo(False)._pan_open_path()
        for one in self:
            folder = one.directory_id._origin
            path = paths.get(folder.id)
            if path is None or (path and not path[0].parent_id):
                continue
            names = [*path.mapped("name"), one.name]
            one.path_names = "/".join(names) if all(names) else ""
            one.path_json = json.dumps(json.loads(one.path_json)[-len(names) :])
        return res


class PanDocumentsWindow(models.AbstractModel):
    _name = "pan.documents.window"
    _inherit = "pan.documents.reader"
    _description = "Window about files and folders"

    @api.model
    def _pan_pointers(self):
        return [
            name
            for name, field in self._fields.items()
            if field.store
            and field.type in ("many2one", "many2many")
            and field.comodel_name in OURS
        ]

    @api.model
    def _pan_only_open(self, values):
        """These defaults, without what the user cannot open."""
        out = dict(values)
        for name in self._pan_pointers():
            value = out.get(name)
            if self._fields[name].type != "many2one" or not value:
                continue
            one = self.env[self._fields[name].comodel_name].browse(value)
            if not one.exists() or not one.has_access("read"):
                out[name] = False
        return out

    def _pan_check_pointers(self, names):
        if self.env.su:
            return
        for name in set(names) & set(self._pan_pointers()):
            to = self.sudo()[name].sudo(False)
            if to != to._filtered_access("read"):
                raise AccessError(
                    self.env._("You do not have the right to open this file or folder.")
                )

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._pan_check_pointers(self._fields)
        return records

    def write(self, vals):
        res = super().write(vals)
        self._pan_check_pointers(vals)
        return res

    @api.model
    def default_get(self, fields):
        res = super().default_get(fields)
        return res if self.env.su else self._pan_only_open(res)


class PanDocumentsShare(models.TransientModel):
    _name = "pan.documents.share"
    _inherit = ["pan.documents.share", "pan.documents.window"]


class WizardDmsFileMove(models.TransientModel):
    _name = "wizard.dms.file.move"
    _inherit = ["wizard.dms.file.move", "pan.documents.window"]


class PanDocumentsRequest(models.Model):
    _name = "pan.documents.request"
    _inherit = ["pan.documents.request", "pan.documents.reader"]

    # Its file can be in a folder that who asked for it cannot open: it is not
    # refused here, see `_pan_check_place`, and has no name for them.


class PanDocumentsAccess(models.Model):
    _name = "pan.documents.access"
    _inherit = ["pan.documents.access", "pan.documents.reader"]


class PanDocumentsVersion(models.Model):
    _name = "pan.documents.version"
    _inherit = ["pan.documents.version", "pan.documents.reader"]


class PanDocumentsApp(models.Model):
    _name = "pan.documents.app"
    _inherit = ["pan.documents.app", "pan.documents.reader"]


class IrRule(models.Model):
    _inherit = "ir.rule"

    def _make_access_error(self, operation, records):
        """In debug mode the error of Odoo names the records."""
        if records._name in OURS:
            records = records.with_context(**{READER: True})
        return super()._make_access_error(operation, records)
