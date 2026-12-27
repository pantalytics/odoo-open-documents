# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64

from odoo import fields, models


class SignOcaRequest(models.Model):
    _inherit = "sign.oca.request"

    pan_filed_by_id = fields.Many2one(
        "res.users",
        string="Filed in Documents by",
        copy=False,
        readonly=True,
        help="Who sent it, when they may add files where the file is.",
    )

    def _pan_status_fields(self):
        """Sign lets nobody fill these in."""
        return super()._pan_status_fields() | {"pan_filed_by_id"}

    def action_send(self, sign_now=False, message=""):
        """Who sends it decides which PDF is filed next to the file, so it is filed
        only when they may add files there."""
        for one in self.filtered(lambda one: one.state == "1_draft"):
            source, user = one._pan_file(), self.env.user
            if user._is_superuser():
                user = one.sudo().user_id
            may = source and one._pan_may_file(source, user)
            one.sudo().pan_filed_by_id = user if may else False
        return super().action_send(sign_now=sign_now, message=message)

    def _pan_file(self):
        """The file of Documents this is about, as superuser."""
        source = self.sudo().record_ref
        if source and source._name == "dms.file" and source.exists():
            return source
        return self.env["dms.file"].sudo()

    def _pan_may_file(self, source, user):
        """Whether this user may add a file next to `source`."""
        if source.pan_of_model:
            if source.pan_of_model not in self.env:
                return False
            record = self.env[source.pan_of_model].sudo().browse(source.pan_of_id)
            return bool(record.exists()) and record.with_user(user).has_access("write")
        folder = source.directory_id.with_user(user)
        return folder.has_access("read") and folder.has_access("create")

    def _pan_finalize(self):
        """The signed copy goes in the folder the file is in now."""
        had = self.sudo().pan_signed_attachment_id
        res = super()._pan_finalize()
        attachment = self.sudo().pan_signed_attachment_id
        if attachment and attachment != had:
            self._pan_to_folder(attachment)
        return res

    def _pan_to_folder(self, attachment):
        # The last signer does this, who has no rights here: it is the sender who
        # files it. The file can be in another folder by now.
        source, sender = self._pan_file(), self.sudo().pan_filed_by_id
        if not source or not sender or not self._pan_may_file(source, sender):
            return
        content = attachment.raw
        if source.directory_id.pan_trash_date and not source.pan_of_model:
            # Nothing is filed in the trash. Sign put the copy in its chatter.
            return
        values = {
            "tag_ids": [(6, 0, source.tag_ids.ids)],
            "category_id": source.category_id.id,
            "pan_partner_id": source.pan_partner_id.id,
            "pan_owner_id": sender.id,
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
