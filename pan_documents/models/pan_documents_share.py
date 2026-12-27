# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The Share dialog: who has access, one more person, colleagues, the link."""

import json

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from .pan_documents_access import ROLES

GENERAL = ("internal_access", "link_access", "link_until", "has_password")
REPLACED = ("dms.wizard_dms_directory_share_action", "dms.wizard_dms_file_share_action")


class PanDocumentsShare(models.TransientModel):
    _name = "pan.documents.share"
    _description = "Share a File or Folder"

    directory_id = fields.Many2one("dms.directory", readonly=True, ondelete="cascade")
    file_id = fields.Many2one("dms.file", readonly=True, ondelete="cascade")
    may_edit = fields.Boolean(compute="_compute_may")
    may_open_to_all = fields.Boolean(compute="_compute_may")

    partner_ids = fields.Many2many("res.partner", string="People")
    role = fields.Selection(ROLES, default="view", required=True)
    expiration_date = fields.Datetime(string="Ends on")
    notify = fields.Boolean(string="Send Email", default=True)
    message = fields.Text()

    # The rows themselves: what is changed here is written on them.
    access_ids = fields.Many2many("pan.documents.access", string="People with Access")
    internal_access = fields.Selection(ROLES, string="Internal Users")
    link_access = fields.Selection(
        [("none", "None"), *ROLES], string="Anyone with the Link", required=True
    )
    link_until = fields.Date(string="Link ends on")
    link_password = fields.Char(string="New Password")
    has_password = fields.Boolean(string="Password")
    # As it was when the dialog opened: only what is changed in it is written, not
    # what a colleague changed in the meantime.
    opened_with = fields.Char()
    share_link = fields.Char(string="Link", compute="_compute_share_link")

    def _pan_target(self):
        self.ensure_one()
        return self.directory_id or self.file_id

    @api.depends("directory_id", "file_id")
    def _compute_may(self):
        for wizard in self:
            target = wizard._pan_target()
            may_edit = bool(target) and not target._pan_share_problem("edit")
            wizard.may_edit = may_edit
            wizard.may_open_to_all = bool(target) and (
                target._name == "dms.file" or target._pan_decides_access()
            )

    @api.depends("directory_id", "file_id")
    def _compute_share_link(self):
        for wizard in self:
            target = wizard._pan_target()
            wizard.share_link = (
                target.sudo().access_token
                and not target._pan_share_problem("view")
                and target.get_base_url() + target.get_portal_url()
            )

    @api.model
    def default_get(self, fields):
        res = super().default_get(fields)
        context = self.env.context
        model, res_id = context.get("active_model"), context.get("active_id")
        if model not in ("dms.directory", "dms.file") or not res_id:
            raise UserError(self.env._("Choose what to share."))
        target = self.env[model].browse(res_id).exists()
        if not target:
            raise UserError(self.env._("Choose what to share."))
        target._pan_check_share("view")
        one = target.sudo()
        link = "none"
        if one.access_token:
            link = (
                "edit" if model == "dms.directory" and one.pan_link_upload else "view"
            )
        values = {
            target._pan_share_field: target.id,
            "access_ids": [Command.set(one.pan_access_ids.ids)],
            "internal_access": one.pan_internal_access,
            "link_access": link,
            "link_until": one.pan_link_until,
            "has_password": bool(one.pan_link_password),
        }
        values["opened_with"] = json.dumps(
            {name: values[name] for name in GENERAL}, default=str
        )
        res.update({name: value for name, value in values.items() if name in fields})
        return res

    @api.onchange("link_password")
    def _onchange_link_password(self):
        if self.link_password:
            self.has_password = True

    def _pan_there(self, vals):
        """These values without the rows that somebody removed since."""
        if not vals.get("access_ids"):
            return vals
        ids = {
            number
            for one in vals["access_ids"]
            for number in (one[2] if one[0] == Command.SET else [one[1]])
        }
        there = set(self.env["pan.documents.access"].browse(ids).exists().ids)
        rows = []
        for one in vals["access_ids"]:
            if one[0] == Command.SET:
                rows.append(Command.set([i for i in one[2] if i in there]))
            elif one[1] in there or one[0] in (Command.CREATE, Command.CLEAR):
                rows.append(one)
        return dict(vals, access_ids=rows)

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._pan_there(vals) for vals in vals_list])

    def write(self, vals):
        return super().write(self._pan_there(vals))

    def onchange(self, values, field_names, fields_spec):
        return super().onchange(self._pan_there(values), field_names, fields_spec)

    def _pan_changes(self):
        """What this user changed of what every colleague and the link may do."""
        before = json.loads(self.opened_with or "{}")
        now = {
            "internal_access": self.internal_access,
            "link_access": self.link_access,
            "link_until": self.link_until and str(self.link_until),
            "has_password": self.has_password,
        }
        changed = {name for name in GENERAL if now[name] != before.get(name, False)}
        changes = {}
        if "internal_access" in changed:
            changes["internal"] = self.internal_access or False
        if "link_access" in changed:
            changes["link"] = self.link_access != "none"
            changes["upload"] = self.link_access == "edit"
        if "link_until" in changed:
            changes["until"] = self.link_until
        if self.link_password:
            changes["password"] = self.link_password
        elif "has_password" in changed:
            if self.has_password:
                raise UserError(self.env._("Type a password for the link."))
            changes["password"] = False
        return changes

    def action_share(self):
        self.ensure_one()
        target = self._pan_target()
        target._pan_check_share("view")
        one = target.sudo()
        had_link = one.access_token
        if self.partner_ids:
            target._pan_share_with(
                self.partner_ids,
                self.role,
                self.expiration_date,
                notify=self.notify,
                message=self.message,
            )
        changes = self._pan_changes()
        if changes:
            target._pan_set_general(**changes)
        self.link_password = False
        if self.link_access != "none" and one.access_token and not had_link:
            return target.action_pan_share()
        return {"type": "ir.actions.act_window_close"}


class IrActionsActions(models.Model):
    _inherit = "ir.actions.actions"

    def get_bindings(self, model_name):
        """One Share in the Action menu: ours has the link of dms in it."""
        result = super().get_bindings(model_name)
        if model_name in ("dms.directory", "dms.file") and result.get("action"):
            theirs = {
                action.id
                for name in REPLACED
                if (action := self.env.ref(name, raise_if_not_found=False))
            }
            result["action"] = [a for a in result["action"] if a["id"] not in theirs]
        return result
