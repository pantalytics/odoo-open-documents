# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""A file in the folder of a record and the attachment in its chatter are one."""

from odoo import fields, models


class IrAttachment(models.Model):
    _inherit = "ir.attachment"

    pan_left_documents = fields.Boolean(
        string="Moved out in Documents",
        prefetch=False,
        copy=False,
        readonly=True,
        help="Its file was moved to a folder that is not of this record. The "
        "Documents button does not make a file of it again.",
    )

    def write(self, vals):
        """Of another record it is a new attachment there."""
        if {"res_model", "res_id"} & set(vals) and not self.env.context.get("dms_file"):
            if any(self.sudo().mapped("pan_left_documents")):
                vals = dict(vals, pan_left_documents=False)
        return super().write(vals)


class DmsFile(models.Model):
    _inherit = "dms.file"

    def write(self, vals):
        """The chatter shows the new name. Not for a number that a move gives."""
        res = super().write(vals)
        typed = "name" in vals and "directory_id" not in vals
        if typed and not self.env.context.get("pan_provider_echo"):
            for dms_file in self.filtered(lambda f: f._pan_is_of_record()):
                attachment = dms_file.sudo().attachment_id
                if attachment.name != dms_file.name:
                    attachment.with_context(dms_file=True).name = dms_file.name
        return res

    def _pan_own_content(self):
        left = self.sudo().attachment_id
        res = super()._pan_own_content()
        left.with_context(dms_file=True).pan_left_documents = True
        return res
