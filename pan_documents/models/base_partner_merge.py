# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models


class MergePartnerAutomatic(models.TransientModel):
    _inherit = "base.partner.merge.automatic.wizard"

    @api.model
    def _update_reference_fields_generic(
        self, referenced_model, src_records, dst_record, additional_update_records=None
    ):
        """Every merge comes by here, before it deletes the records it merged,
        and a deleted record's folder goes with it."""
        self.env["pan.documents.setup"]._pan_merge_folders(src_records, dst_record)
        self.env["pan.documents.request"].sudo().search(
            [("res_model", "=", dst_record._name), ("res_id", "in", src_records.ids)]
        ).write({"res_id": dst_record.id})
        return super()._update_reference_fields_generic(
            referenced_model, src_records, dst_record, additional_update_records
        )

    @api.model
    def _update_foreign_keys_generic(self, model, src_records, dst_record):
        """Where both had access, the merge deletes one of the two at random."""
        if model == "res.partner":
            self.env["pan.documents.access"]._pan_merge(src_records, dst_record)
        return super()._update_foreign_keys_generic(model, src_records, dst_record)
