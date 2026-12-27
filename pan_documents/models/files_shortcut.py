# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""A shortcut: an entry in another folder that points to a file. It has a name of
its own; the content, and who can open it, are those of the file."""

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain


class DmsFile(models.Model):
    _inherit = "dms.file"

    pan_shortcut_id = fields.Many2one(
        "dms.file",
        string="Shortcut to",
        copy=True,
        readonly=True,
        index="btree_not_null",
        ondelete="cascade",
    )

    mimetype = fields.Char(recursive=True)
    extension = fields.Char(recursive=True)
    human_size = fields.Char(recursive=True)

    @property
    def _pan_follow_fields(self):
        return super()._pan_follow_fields | {"pan_shortcut_id"}

    # -- who opens it ------------------------------------------------------

    @api.model
    def _get_permission_domain(self, operator, value, operation):
        """Whoever can open the folder it is in, and the file it points to."""
        domain = Domain(super()._get_permission_domain("in", [True], operation))
        if not self.sudo(False).env.su:
            read = domain
            if operation != "read":
                read = Domain(super()._get_permission_domain("in", [True], "read"))
            domain &= Domain("pan_shortcut_id", "=", False) | Domain(
                "pan_shortcut_id", "any!", read
            )
        return domain if operator == "in" else ~domain

    def check_access_token(self, access_token=False):
        res = super().check_access_token(access_token)
        original = self.sudo().pan_shortcut_id
        if res and original:
            return original.check_access_token(access_token)
        return res

    # -- what it shows -----------------------------------------------------

    def _compute_content(self):
        shortcuts = self.filtered(lambda f: f.sudo().pan_shortcut_id)
        for one in shortcuts:
            original = one.sudo().pan_shortcut_id.with_env(self.env)
            one.content = original.content
        return super(DmsFile, self - shortcuts)._compute_content()

    @api.depends("pan_shortcut_id.mimetype")
    def _compute_mimetype(self):
        shortcuts = self.filtered("pan_shortcut_id")
        for one in shortcuts:
            one.mimetype = one.sudo().pan_shortcut_id.mimetype
        return super(DmsFile, self - shortcuts)._compute_mimetype()

    @api.depends("pan_shortcut_id.extension")
    def _compute_extension(self):
        shortcuts = self.filtered("pan_shortcut_id")
        for one in shortcuts:
            one.extension = one.sudo().pan_shortcut_id.extension
        return super(DmsFile, self - shortcuts)._compute_extension()

    @api.depends("pan_shortcut_id.human_size")
    def _compute_human_size(self):
        shortcuts = self.filtered("pan_shortcut_id")
        for one in shortcuts:
            one.human_size = one.sudo().pan_shortcut_id.human_size
        return super(DmsFile, self - shortcuts)._compute_human_size()

    def _compute_image_1920(self):
        """The picture is the one of the file, see `_compute_icon_url`."""
        shortcuts = self.filtered("pan_shortcut_id")
        shortcuts.image_1920 = False
        return super(DmsFile, self - shortcuts)._compute_image_1920()

    @api.depends("pan_shortcut_id.image_128")
    def _compute_icon_url(self):
        shortcuts = self.filtered("pan_shortcut_id")
        for one in shortcuts:
            one.icon_url = one.sudo().pan_shortcut_id.icon_url
        return super(DmsFile, self - shortcuts)._compute_icon_url()

    @api.depends("pan_shortcut_id")
    def _compute_migration(self):
        shortcuts = self.filtered("pan_shortcut_id")
        shortcuts.migration = self.env._("Shortcut")
        shortcuts.require_migration = False
        return super(DmsFile, self - shortcuts)._compute_migration()

    # -- making one --------------------------------------------------------

    def _pan_make_shortcuts(self, folder):
        """Shortcuts to these files in `folder`."""
        self.check_access("read")
        vals_list = []
        for dms_file in self:
            original = dms_file.sudo().pan_shortcut_id or dms_file.sudo()
            if original.pan_trash_date:
                raise UserError(self.env._("%s is in the trash.", dms_file.name))
            if original.pan_url and not original.content:
                # A web address is a pointer already.
                values = {"pan_url": original.pan_url}
            else:
                values = {"pan_shortcut_id": original.id, "attachment_id": False}
            vals_list.append(
                dict(
                    values,
                    name=dms_file.name,
                    directory_id=folder.id,
                )
            )
        return self.with_context(pan_free_names=True).create(vals_list)

    @api.model
    def _pan_check_new(self, vals_list):
        """A shortcut points to a file one can open."""
        ids = [v["pan_shortcut_id"] for v in vals_list if v.get("pan_shortcut_id")]
        self.browse(ids).check_access("read")
        vals_list = [
            {name: v for name, v in vals.items() if name != "pan_shortcut_id"}
            for vals in vals_list
        ]
        return super()._pan_check_new(vals_list)

    @api.constrains("pan_shortcut_id")
    def _check_pan_shortcut(self):
        for one in self.sudo().filtered("pan_shortcut_id"):
            if one.pan_shortcut_id == one or one.pan_shortcut_id.pan_shortcut_id:
                raise ValidationError(self.env._("A shortcut points to a file."))

    def copy_data(self, default=None):
        """The copy of a shortcut points to the same file."""
        vals_list = super().copy_data(default)
        for one, vals in zip(self, vals_list, strict=True):
            original = one.sudo().pan_shortcut_id
            if original:
                vals.pop("content", None)
                vals["pan_shortcut_id"] = original.id
                vals["attachment_id"] = False
        return vals_list

    def write(self, vals):
        if "content" in vals and any(self.sudo().mapped("pan_shortcut_id")):
            raise UserError(
                self.env._("This is a shortcut. Change the file it points to.")
            )
        return super().write(vals)

    def action_pan_open_original(self):
        self.ensure_one()
        original = self.sudo().pan_shortcut_id.sudo(self.env.su) or self
        original.check_access("read")
        return {
            "type": "ir.actions.act_window",
            "res_model": "dms.file",
            "res_id": original.id,
            "views": [(False, "form")],
        }
