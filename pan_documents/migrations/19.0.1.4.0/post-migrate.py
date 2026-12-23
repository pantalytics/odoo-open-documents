# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_documents.hooks import give_company


def migrate(cr, version):
    """Files and folders have a company since this version."""
    give_company(cr)
