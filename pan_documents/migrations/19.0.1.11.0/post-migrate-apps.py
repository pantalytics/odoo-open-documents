# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The bridges to Accounting and Sign came with this version. An update does not
install a new module by itself, also not one that is there for two installed apps.

The lines of File Centralization are made by the setup, and are off: a company that
has Documents already switches an app on itself.
"""

from odoo import SUPERUSER_ID, api

BRIDGES = {"pan_documents_account": "account", "pan_documents_sign": "pan_sign"}


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    Module = env["ir.module.module"]
    installed = ("installed", "to upgrade")
    for bridge, app in BRIDGES.items():
        there = Module.search([("name", "=", app), ("state", "in", installed)])
        ours = Module.search([("name", "=", bridge), ("state", "=", "uninstalled")])
        if there and ours:
            ours.button_install()
