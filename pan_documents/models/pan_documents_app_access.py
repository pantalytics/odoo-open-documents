# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Who opens the files of the apps: who may open the record they are of."""

from odoo import api, fields, models
from odoo.addons.dms.models.dms_file import DMSFile
from odoo.fields import Domain


class DmsSecurityMixin(models.AbstractModel):
    _inherit = "dms.security.mixin"

    @api.model
    def _pan_models_closed(self):
        """Models of which this user sees nothing here, whatever Odoo lets them
        read: a system administrator without HR rights can read employees."""
        user = self.env.user
        return [
            model
            for model, spec in self.env["pan.documents.app"]._pan_known().items()
            if spec.get("groups") and not user.has_groups(spec["groups"])
        ]

    @api.model
    def _get_domain_by_inheritance(self, operation):
        domain = super()._get_domain_by_inheritance(operation)
        if self.env.su:
            return domain
        closed = self._pan_models_closed()
        return Domain(domain) & ~Domain("res_model", "in", closed)


class DmsFile(models.Model):
    _inherit = "dms.file"

    # The record whose attachment this is, when that is not the one of the folder:
    # a bill, in the folder of its journal.
    pan_of_model = fields.Char(readonly=True, copy=False)
    pan_of_id = fields.Many2oneReference(
        string="File of", model_field="pan_of_model", readonly=True, copy=False
    )
    _pan_of_idx = models.Index(
        "(pan_of_model, pan_of_id) WHERE pan_of_model IS NOT NULL"
    )

    @api.model
    def _get_domain_by_inheritance(self, operation):
        domain = super()._get_domain_by_inheritance(operation)
        if self.env.su:
            return domain
        own = Domain(domain) & Domain("pan_of_model", "=", False)
        user = self.env.user
        for model, spec in self.env["pan.documents.app"]._pan_known().items():
            if spec.get("own_groups") and not user.has_groups(spec["own_groups"]):
                own &= Domain("res_model", "!=", model)
        if user.share:
            return own
        return own | self._pan_domain_of_records(operation)

    @api.model
    def _pan_domain_of_records(self, operation):
        """The files of records that have no folder of their own, by the access
        to those records."""
        Rule = self.env["ir.rule"]
        self.sudo().flush_model(["pan_of_model"])
        self.env.cr.execute(
            "SELECT DISTINCT pan_of_model FROM dms_file WHERE pan_of_model IS NOT NULL"
        )
        found = []
        for (model,) in self.env.cr.fetchall():
            Model = self.env.get(model)
            if Model is None or not Model.has_access(operation):
                continue
            records = Model.sudo().with_context(active_test=False)
            query = records._search(Rule._compute_domain(model, operation))
            found.append(
                Domain("pan_of_model", "=", model) & Domain("pan_of_id", "in", query)
            )
        follows = Domain(
            "directory_id.storage_id_inherit_access_from_parent_record", "=", True
        )
        closed = Domain("res_model", "in", self._pan_models_closed())
        return follows & ~closed & Domain.OR(found)

    def check_access(self, operation):
        """dms asks for the same right on the folder. The folder of a journal is
        for who may change journals, the files in it for who may change the bill."""
        of_other = self.browse()
        if operation != "read" and not self.env.su:
            sudo = self.sudo()
            of_other = sudo.filtered("pan_of_model").sudo(False)
        if of_other:
            of_other.directory_id.check_access("read")
            super(DMSFile, of_other).check_access(operation)
        if self - of_other or not self:
            super(DmsFile, self - of_other).check_access(operation)

    def _pan_is_of_record(self, folder=None):
        self_sudo = self.sudo()
        attachment = self_sudo.attachment_id
        if not self_sudo.pan_of_model or not attachment:
            return super()._pan_is_of_record(folder)
        folder = (folder or self.directory_id).sudo()
        record = (self_sudo.pan_of_model, self_sudo.pan_of_id)
        if (attachment.res_model, attachment.res_id) != record:
            return False
        target = self.env["pan.documents.app"]._pan_target(*record)
        return (folder.res_model, folder.res_id) == target

    def _pan_own_content(self):
        """Moved out of there it is a file of its own, still about that record."""
        res = super()._pan_own_content()
        self.sudo().filtered("pan_of_model")._pan_echo(
            {"pan_of_model": False, "pan_of_id": False}
        )
        return res
