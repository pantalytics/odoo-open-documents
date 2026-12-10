# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Every change to a file is told to its storage's cloud provider, if any.

A provider call runs inside the user's transaction, in a savepoint. When it
fails, the failure is logged and kept on the file (`pan_sync_error`) and the
user's action (a chatter post, a mail to documents@, an upload) goes on.
See `pan.documents.storage.provider` for what a provider may do there.
"""

import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

CONTENT_FIELDS = {"content"}


class DmsFile(models.Model):
    _inherit = "dms.file"

    pan_remote_ref = fields.Char(
        string="Cloud reference",
        copy=False,
        readonly=True,
        help="The id of this file at the storage's cloud provider.",
    )
    pan_sync_error = fields.Char(
        string="Cloud sync error",
        copy=False,
        readonly=True,
        help="Why the last change of this file did not reach the cloud drive.",
    )

    def _pan_provider_name(self):
        storage = self.sudo().storage_id
        provider = storage and storage._pan_provider()
        return provider._name if provider is not None else None

    def _pan_by_provider(self):
        """{provider: files} for the files whose storage has one."""
        result = {}
        for dms_file in self:
            name = dms_file._pan_provider_name()
            if name:
                result.setdefault(name, self.browse())
                result[name] |= dms_file
        return result

    def _pan_echo(self, values):
        self.sudo().with_context(pan_provider_echo=True).write(values)

    def _pan_call(self, provider_name, method, *args):
        """Call the provider for this one file. True when it went through."""
        self.ensure_one()
        provider = self.env[provider_name].sudo()
        try:
            with self.env.cr.savepoint():
                result = getattr(provider, method)(self.sudo(), *args)
        except Exception as error:
            _logger.exception(
                "Documents Pro: %s %s failed for file %s",
                provider_name,
                method,
                self.id,
            )
            self._pan_echo({"pan_sync_error": f"{method}: {error}"[:500]})
            return False, None
        if self.pan_sync_error:
            self._pan_echo({"pan_sync_error": False})
        return True, result

    def _pan_upload(self):
        for name, files in self._pan_by_provider().items():
            for dms_file in files:
                ok, ref = dms_file._pan_call(name, "_upload")
                if ok and ref and ref != dms_file.pan_remote_ref:
                    dms_file._pan_echo({"pan_remote_ref": ref})

    def _pan_size_from_attachment(self):
        """dms leaves size and checksum empty on a file that links a chatter
        attachment, so the list showed 0 bytes. The attachment knows both."""
        for dms_file in self.sudo().filtered(lambda f: f.attachment_id and not f.size):
            dms_file._pan_echo(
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

    def _pan_moved(self, before):
        """Tell the providers a file changed folder.

        Same provider: `_move`. Another provider, or none on one side: the
        old one deletes, the new one uploads, so no file stays behind at a
        provider that no longer holds its folder.
        """
        for dms_file in self:
            old_provider, old_directory = before[dms_file.id]
            if old_directory == dms_file.directory_id:
                continue
            new_provider = dms_file._pan_provider_name()
            if old_provider and old_provider == new_provider:
                dms_file._pan_call(new_provider, "_move", old_directory)
                continue
            if old_provider:
                ok, _result = dms_file._pan_call(old_provider, "_delete")
                if ok:
                    dms_file._pan_echo({"pan_remote_ref": False})
            if new_provider:
                ok, ref = dms_file._pan_call(new_provider, "_upload")
                if ok and ref:
                    dms_file._pan_echo({"pan_remote_ref": ref})

    def write(self, vals):
        if self.env.context.get("pan_provider_echo"):
            return super().write(vals)
        old_names = {f.id: f.name for f in self} if "name" in vals else {}
        before = {}
        if "directory_id" in vals:
            before = {
                f.id: (f._pan_provider_name(), f.sudo().directory_id) for f in self
            }
        res = super().write(vals)
        if before:
            self._pan_moved(before)
        if CONTENT_FIELDS & set(vals):
            self._pan_upload()
        if old_names:
            for name, files in self._pan_by_provider().items():
                for dms_file in files:
                    if old_names[dms_file.id] != dms_file.name:
                        dms_file._pan_call(name, "_rename", old_names[dms_file.id])
        return res

    def unlink(self):
        # Refuse before the provider deletes anything it cannot undo.
        self.check_access("unlink")
        for name, files in self._pan_by_provider().items():
            for dms_file in files:
                dms_file._pan_call(name, "_delete")
        return super().unlink()
