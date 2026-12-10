# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models
from odoo.exceptions import UserError

from .pan_documents_setup import RECORD_FOLDERS


class Base(models.AbstractModel):
    _inherit = "base"

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        # Sales and Project are not dependencies, so their records are met
        # here rather than on their own models.
        if self._name in RECORD_FOLDERS and not self.env.context.get(
            "pan_documents_no_folder"
        ):
            self.env["pan.documents.setup"]._pan_folders_for(records)
        return records

    def action_pan_documents(self):
        """The Documents button: the record's files, its folder ready."""
        self.ensure_one()
        if self._name not in RECORD_FOLDERS:
            raise UserError(self.env._("Documents has no folder for this record."))
        self.check_access("read")
        folder = self.env["pan.documents.setup"]._pan_folders_for(self, force=True)
        action = self.env["ir.actions.act_window"]._for_xml_id("dms.action_dms_file")
        action["display_name"] = self.env._("Documents")
        action["domain"] = [("directory_id", "in", folder.ids)]
        action["context"] = {
            "default_directory_id": folder[:1].id,
            "searchpanel_default_directory_id": folder[:1].id,
        }
        return action
