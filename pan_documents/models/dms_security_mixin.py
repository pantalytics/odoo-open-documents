# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""A portal user gets nothing from the record folders by inheritance.

dms lets anyone who can read a record read its folder and every file in it.
A portal user can read their own company and their own orders, so the
portal's /my/dms listed those folders, internal notes' attachments
included, which the chatter never shows them. Internal users keep the
inherited access; a folder shared on purpose goes by access token, which
does not pass through here.
"""

from odoo import api, models
from odoo.fields import Domain


class DmsSecurityMixin(models.AbstractModel):
    _inherit = "dms.security.mixin"

    @api.model
    def _get_domain_by_inheritance(self, operation):
        domain = super()._get_domain_by_inheritance(operation)
        if self.env.su or not self.env.user.share:
            return domain
        storages = self.env["dms.storage"].sudo().search([("pan_role", "=", "records")])
        if not storages:
            return domain
        field = "storage_id"
        if self._name != "dms.directory":
            field = f"{self._directory_field}.storage_id"
        return Domain.AND([Domain(domain), Domain(field, "not in", storages.ids)])
