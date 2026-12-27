# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models

from .pan_documents_setup import RECORD_FOLDERS


class IrAttachment(models.Model):
    _inherit = "ir.attachment"

    def _dms_operations(self):
        # The value of a binary field (a logo, a cached report) is stored as
        # an attachment on the record too. It is not a document. The names are
        # as they come: two mails with an image001.png, or one with a slash.
        documents = self.filtered(lambda a: not a.res_field)
        documents = documents._pan_leave_out()
        res = super(
            IrAttachment, documents.with_context(pan_free_names=True)
        )._dms_operations()
        documents._pan_tag_files()
        self.env["pan.documents.app"]._pan_file(self)
        return res

    def _pan_tag_files(self):
        """The tags an app of dms's own road gives its files."""
        tags = self.env["pan.documents.app"]._pan_on()["tags"]
        for one in self:
            if one.res_id and one.res_model in RECORD_FOLDERS and one.res_model in tags:
                self.env["dms.file"].sudo().search(
                    [("attachment_id", "=", one.id), ("tag_ids", "=", False)]
                ).tag_ids = list(tags[one.res_model])

    def write(self, vals):
        """An attachment that goes to another record goes to its folder. Mail and
        Accounting make one first and say whose it is after that."""
        res = super().write(vals)
        if {"res_model", "res_id", "res_field"} & set(
            vals
        ) and not self.env.context.get("dms_file"):
            self.env["pan.documents.app"]._pan_file(self, moved=True)
        return res

    def _pan_leave_out(self):
        """These without the ones dms would refuse, which stopped the message
        they came with. The record says which ones are not in Documents."""
        File = self.env["dms.file"].sudo()
        told = self.env.cr.precommit.data.setdefault("pan_documents.left_out", set())
        taken = self.browse()
        for one in self:
            why = None
            if one.res_id and one.res_model and one.res_model in self.env:
                if self._dms_operations_from_model(one.res_model):
                    sudo = one.sudo()
                    why = File._pan_not_taken(one.name, sudo.file_size, sudo.mimetype)
            if not why:
                taken |= one
            elif one.id not in told:
                told.add(one.id)
                record = self.env[one.res_model].browse(one.res_id)
                File._pan_log_left_out(record, [(one.name, why)])
        return taken

    def _get_dms_directories(self, res_model, res_id):
        """The folders there are, also those the user cannot open: dms makes a
        folder when it finds none."""
        return super(IrAttachment, self.sudo())._get_dms_directories(res_model, res_id)

    def _dms_directories_create(self):
        record = self.env[self.res_model].browse(self.res_id)
        Setup = self.env["pan.documents.setup"]
        Setup._pan_one_at_a_time(record)
        return super(IrAttachment, Setup._pan_plain(self))._dms_directories_create()

    def unlink(self):
        """Whoever may delete the attachment takes it out of Documents too, also
        a colleague without the Documents app."""
        if self.ids and not self.env.context.get("dms_file"):
            self.check_access("unlink")
            files = self.env["dms.file"].sudo().with_context(active_test=False)
            files = files.search([("attachment_id", "in", self.ids)])
            # Changed since in Documents: that is no longer this attachment.
            own = files.filtered(lambda f: f._pan_has_own_content())
            own._pan_echo({"attachment_id": False})
            (files - own).with_context(dms_file=True).unlink()
            # The files are gone: nothing to look for any more.
            self = self.with_context(dms_file=True)
        return super(IrAttachment, self).unlink()
