# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64

from odoo import fields, models
from odoo.exceptions import UserError


class PanDocumentsAdd(models.TransientModel):
    _name = "pan.documents.add"
    _inherit = "pan.documents.window"
    _description = "Add to Documents"

    attachment_ids = fields.Many2many("ir.attachment", string="Files", readonly=True)
    directory_id = fields.Many2one(
        "dms.directory",
        string="Folder",
        required=True,
        domain="[('permission_create', '=', True), "
        "('storage_id_save_type', '!=', 'attachment')]",
        context={"dms_directory_show_path": True},
    )
    tag_ids = fields.Many2many("dms.tag", string="Tags")

    def action_add(self):
        """A copy in the folder. It says which record it came from."""
        self.ensure_one()
        attachments = self.attachment_ids
        attachments.check_access("read")
        if not attachments:
            raise UserError(self.env._("The attachment is gone."))
        vals_list = []
        for one in attachments:
            record = one.res_model in self.env and one.res_id
            if one.type == "url":
                what = {"pan_url": one.url}
            else:
                what = {"content": base64.b64encode(one.raw or b"")}
            vals_list.append(
                {
                    "name": one.name,
                    "directory_id": self.directory_id.id,
                    "tag_ids": [fields.Command.set(self.tag_ids.ids)],
                    "pan_record_ref": f"{one.res_model},{one.res_id}"
                    if record
                    else False,
                    **what,
                }
            )
        files = self.env["dms.file"].with_context(pan_free_names=True).create(vals_list)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "success",
                "message": self.env._(
                    "%(file)s is in %(folder)s.",
                    file=", ".join(files.mapped("name")),
                    folder=self.directory_id.name,
                ),
                "next": {"type": "ir.actions.act_window_close"},
            },
        }
