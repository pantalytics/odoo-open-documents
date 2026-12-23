# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models


class IrAttachment(models.Model):
    _inherit = "ir.attachment"

    def _dms_operations(self):
        # The value of a binary field (a logo, a cached report) is stored as
        # an attachment on the record too. It is not a document. The names are
        # as they come: two mails with an image001.png, or one with a slash.
        documents = self.filtered(lambda a: not a.res_field)
        return super(
            IrAttachment, documents.with_context(pan_free_names=True)
        )._dms_operations()

    def _get_dms_directories(self, res_model, res_id):
        """The folders there are, also those the user cannot open: dms makes a
        folder when it finds none."""
        return super(IrAttachment, self.sudo())._get_dms_directories(res_model, res_id)

    def _dms_directories_create(self):
        record = self.env[self.res_model].browse(self.res_id)
        self.env["pan.documents.setup"]._pan_one_at_a_time(record)
        return super()._dms_directories_create()

    def unlink(self):
        """Whoever may delete the attachment takes it out of Documents too, also
        a colleague without the Documents app."""
        if self.ids and not self.env.context.get("dms_file"):
            self.check_access("unlink")
            files = self.env["dms.file"].sudo().with_context(active_test=False)
            files.search([("attachment_id", "in", self.ids)]).with_context(
                dms_file=True
            ).unlink()
            # The files are gone: nothing to look for any more.
            self = self.with_context(dms_file=True)
        return super(IrAttachment, self).unlink()
