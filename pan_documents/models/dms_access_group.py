# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class DmsAccessGroup(models.Model):
    _inherit = "dms.access.group"

    pan_role = fields.Selection(
        [("user", "Documents user"), ("manager", "Documents manager")],
        string="Documents Pro role",
        readonly=True,
        copy=False,
        help="Set on the two groups Documents Pro made, so it finds them again.",
    )
