# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class DmsDirectory(models.Model):
    _inherit = "dms.directory"

    pan_role = fields.Selection(
        [
            ("company", "Company"),
            ("inbox", "Inbox"),
            ("purchases", "Purchases"),
            ("customers", "Customers"),
            ("projects", "Projects"),
            ("sales", "Sales"),
        ],
        string="Documents Pro role",
        readonly=True,
        copy=False,
        help="Set on the folders Documents Pro made, so it finds them again "
        "after a rename.",
    )
