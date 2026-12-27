# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The Share dialog: who has access, one more person, colleagues, the link."""

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from .pan_documents_access import ROLES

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
        res.update({name: value for name, value in values.items() if name in fields})
        return res

    @api.onchange("link_password")
    def _onchange_link_password(self):
        if self.link_password:
            self.has_password = True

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
        if self.has_password and not (self.link_password or one.pan_link_password):
            raise UserError(self.env._("Type a password for the link."))
        password = self.link_password or None
        if not self.has_password and one.pan_link_password:
            password = False
        link = self.link_access != "none"
        changes = {
            "internal": self.internal_access or False,
            "link": link,
            "upload": self.link_access == "edit",
            "until": self.link_until,
            "password": password,
        }
        now = {
            "internal": one.pan_internal_access,
            "link": bool(had_link),
            "upload": "pan_link_upload" in one and one.pan_link_upload,
            "until": one.pan_link_until,
            "password": None,
        }
        changes = {name: value for name, value in changes.items() if value != now[name]}
        if changes:
            target._pan_set_general(**changes)
        self.link_password = False
        if link and not had_link:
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
