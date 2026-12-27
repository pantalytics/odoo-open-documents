# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64

from odoo import models
from odoo.exceptions import UserError


class DmsFile(models.Model):
    _inherit = "dms.file"

    def action_pan_request_signature(self):
        """The window of Sign with this PDF in it. The request is about the file."""
        self.check_access("read")
        if len(self) != 1:
            raise UserError(self.env._("Choose one file to send for signature."))
        self._pan_pdf_reader()
        wizard = self.env["pan.sign.send"].create(
            {
                "res_model": self._name,
                "res_id": self.id,
                "name": self._pan_stem(),
                "source": "upload",
                "upload": base64.b64encode(self._pan_bytes()),
                "upload_name": self.name,
                "signer_ids": [
                    (0, 0, {"partner_id": partner.id})
                    for partner in self.pan_partner_id
                ],
            }
        )
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Request Signature"),
            "res_model": wizard._name,
            "res_id": wizard.id,
            "views": [(False, "form")],
            "target": "new",
        }
