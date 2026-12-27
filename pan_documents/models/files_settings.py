# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging

from odoo import fields, models

_logger = logging.getLogger(__name__)

# The setting and what it is when nobody chose.
TRASH_DAYS = ("pan_documents.trash_days", 30)
VERSIONS = ("pan_documents.versions", 20)
SETTINGS = {
    "pan_documents_trash_days": TRASH_DAYS,
    "pan_documents_versions": VERSIONS,
}


def whole_number(env, name, default):
    value = env["ir.config_parameter"].sudo().get_param(name)
    try:
        return int(value) if value else default
    except ValueError:
        _logger.warning(
            "Documents Pro: the setting %s is not a whole number: %r. %s is used.",
            name,
            value,
            default,
        )
        return default


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    pan_documents_trash_days = fields.Integer(
        string="Deletion delay",
        config_parameter=TRASH_DAYS[0],
        default=TRASH_DAYS[1],
    )
    pan_documents_versions = fields.Integer(
        string="Versions to keep",
        config_parameter=VERSIONS[0],
        default=VERSIONS[1],
    )

    def set_values(self):
        """0 is a choice here. Odoo forgets a setting that is 0."""
        res = super().set_values()
        params = self.env["ir.config_parameter"].sudo()
        for name, (key, _default) in SETTINGS.items():
            if not self[name]:
                params.set_param(key, "0")
        return res
