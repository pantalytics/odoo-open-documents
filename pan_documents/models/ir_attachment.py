# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models


class IrAttachment(models.Model):
    _inherit = "ir.attachment"

    def _dms_operations(self):
        # The value of a binary field (a logo, a cached report) is stored as
        # an attachment on the record too. It is not a document.
        return super(
            IrAttachment, self.filtered(lambda a: not a.res_field)
        )._dms_operations()
