# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Every change to a file is told to its storage's cloud provider, if any."""

from odoo import api, fields, models

CONTENT_FIELDS = {"content"}


class DmsFile(models.Model):
    _inherit = "dms.file"

    pan_remote_ref = fields.Char(
        string="Cloud reference",
        copy=False,
        readonly=True,
        help="The id of this file at the storage's cloud provider.",
    )

    def _pan_by_provider(self):
        """{provider: files} for the files whose storage has one."""
        result = {}
        for dms_file in self:
            storage = dms_file.sudo().storage_id
            provider = storage and storage._pan_provider()
            if provider is not None:
                result.setdefault(provider._name, self.browse())
                result[provider._name] |= dms_file
        return result

    def _pan_upload(self):
        for name, files in self._pan_by_provider().items():
            provider = self.env[name].sudo()
            for dms_file in files:
                ref = provider._upload(dms_file.sudo())
                if ref and ref != dms_file.pan_remote_ref:
                    dms_file.sudo().with_context(pan_provider_echo=True).write(
                        {"pan_remote_ref": ref}
                    )

    def _pan_size_from_attachment(self):
        """dms leaves size and checksum empty on a file that links a chatter
        attachment, so the list showed 0 bytes. The attachment knows both."""
        for dms_file in self.sudo().filtered(lambda f: f.attachment_id and not f.size):
            dms_file.with_context(pan_provider_echo=True).write(
                {
                    "size": dms_file.attachment_id.file_size,
                    "checksum": dms_file.attachment_id.checksum,
                }
            )

    @api.model_create_multi
    def create(self, vals_list):
        files = super().create(vals_list)
        files._pan_size_from_attachment()
        files._pan_upload()
        return files

    def write(self, vals):
        if self.env.context.get("pan_provider_echo"):
            return super().write(vals)
        old_names = {f.id: f.name for f in self} if "name" in vals else {}
        res = super().write(vals)
        if CONTENT_FIELDS & set(vals):
            self._pan_upload()
        if old_names:
            for name, files in self._pan_by_provider().items():
                provider = self.env[name].sudo()
                for dms_file in files:
                    if old_names[dms_file.id] != dms_file.name:
                        provider._rename(dms_file.sudo(), old_names[dms_file.id])
        return res

    def unlink(self):
        # Refuse before the provider deletes anything it cannot undo.
        self.check_access("unlink")
        for name, files in self._pan_by_provider().items():
            provider = self.env[name].sudo()
            for dms_file in files:
                provider._delete(dms_file.sudo())
        return super().unlink()
