# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Files from Documents in a message or on a record. The way back, an attachment that
goes into Documents, is the wizard `pan.documents.add`."""

from odoo import models
from odoo.addons.mail.tools.discuss import Store
from odoo.exceptions import UserError


class DmsFile(models.Model):
    _inherit = "dms.file"

    def pan_attach(self, model, res_id, pending=False):
        """A copy of these files as attachments of a record, or of the message
        somebody is writing. In what the chatter reads."""
        self.check_access("read")
        links = self.filtered("pan_url")
        if links:
            raise UserError(
                self.env._(
                    "%s is a link, not a file. Insert it as a link.",
                    ", ".join(links.mapped("name")),
                )
            )
        if model not in self.env:
            raise UserError(self.env._("The record is gone."))
        record = self.env[model].browse(int(res_id or 0))
        attachments = self._pan_copies_for(None if pending else record)
        if pending:
            # As an upload in the composer: posting gives them their record.
            attachments.sudo().with_context(
                dms_file=True
            ).res_model = "mail.compose.message"
        store = Store().add(
            attachments, extra_fields=attachments._get_store_ownership_fields()
        )
        return {"ids": attachments.ids, "store_data": store.get_result()}

    def pan_links(self):
        """Addresses that open the file for who may see it, and nobody else."""
        self.check_access("read")
        base = self.get_base_url()
        return [
            {
                "name": one.name,
                "url": f"{base}/odoo/action-dms.action_dms_file/{one.id}",
            }
            for one in self
        ]
