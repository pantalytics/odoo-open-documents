# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    def session_info(self):
        """The largest file dms takes, so a larger one is not sent for nothing."""
        info = super().session_info()
        if self.env.user._is_internal():
            info["pan_documents_max_mb"] = self.env["dms.file"]._get_binary_max_size()
        return info
