# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class DmsStorage(models.Model):
    _inherit = "dms.storage"

    pan_role = fields.Selection(
        [("company", "Company"), ("records", "Customers and projects")],
        string="Documents Pro role",
        readonly=True,
        copy=False,
    )
    pan_provider_model = fields.Char(
        string="Cloud provider",
        copy=False,
        help="Technical name of the model that mirrors this storage's files "
        "to a cloud drive (a pan.documents.storage.provider). Empty: the "
        "files stay in Odoo only.",
    )

    def write(self, vals):
        """A link ends when the whole storage closes for someone."""
        closing = {"company_id", "inherit_access_from_parent_record"} & set(vals)
        roots = self.env["dms.directory"].sudo().browse()
        if closing:
            roots = roots.search(
                [("storage_id", "in", self.ids), ("is_root_directory", "=", True)]
            )
        with roots._pan_ends_links(closing):
            return super().write(vals)

    @api.constrains("pan_provider_model")
    def _check_pan_provider_model(self):
        base = type(self.env["pan.documents.storage.provider"])
        for storage in self.filtered("pan_provider_model"):
            provider = self.env.get(storage.pan_provider_model)
            if provider is None or not isinstance(provider, base):
                raise ValidationError(
                    self.env._(
                        "%(model)s is not a cloud provider.",
                        model=storage.pan_provider_model,
                    )
                )

    def _pan_provider(self):
        """The provider of this storage, or None when it has none."""
        self.ensure_one()
        if not self.pan_provider_model:
            return None
        return self.env[self.pan_provider_model]
