# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The update fills new columns and tables."""

from odoo.addons.pan_documents.hooks import give_statistics


def migrate(cr, version):
    give_statistics(cr)
