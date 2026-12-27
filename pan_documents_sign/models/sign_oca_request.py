# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64

from odoo import models
from odoo.addons.pan_documents.models.languages import office


class SignOcaRequest(models.Model):
    _inherit = "sign.oca.request"

    def _pan_finalize(self):
        """The signed copy goes in the folder the file is in now."""
        had = self.sudo().pan_signed_attachment_id
        res = super()._pan_finalize()
        attachment = self.sudo().pan_signed_attachment_id
        if attachment and attachment != had:
            self._pan_to_folder(attachment)
        return res

    def _pan_to_folder(self, attachment):
        # The last signer does this, who has no rights here. Which file it is was
        # decided by the sender, who could read it.
        source = self.sudo().record_ref
        if not source or source._name != "dms.file" or not source.exists():
            return
        content = attachment.raw
        if source.directory_id.pan_trash_date and not source.pan_of_model:
            # Nothing is filed in the trash: the copy stays with the file.
            text = office(self.env)._("The signed copy. The folder is in the trash.")
            source.sudo().message_post(
                body=text, attachments=[(attachment.name, content)]
            )
            return
        values = {
            "tag_ids": [(6, 0, source.tag_ids.ids)],
            "category_id": source.category_id.id,
            "pan_partner_id": source.pan_partner_id.id,
            "pan_owner_id": source.pan_owner_id.id,
            "pan_access_group_ids": [(6, 0, source.pan_access_group_ids.ids)],
        }
        Files = self.env["dms.file"].sudo().with_context(pan_free_names=True)
        if source.pan_of_model:
            copy = attachment.copy(
                {"res_model": source.pan_of_model, "res_id": source.pan_of_id}
            )
            Files.search([("attachment_id", "=", copy.id)]).write(values)
            return
        about = source.pan_record_ref
        Files.create(
            dict(
                values,
                name=attachment.name,
                directory_id=source.directory_id.id,
                content=base64.b64encode(content),
                pan_record_ref=f"{about._name},{about.id}" if about else False,
            )
        )
