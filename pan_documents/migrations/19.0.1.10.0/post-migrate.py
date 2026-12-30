# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """A customer made from a quotation got its address in the name of its folder."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    Setup = env["pan.documents.setup"]
    root = Setup._pan_root("res.partner")
    folders = env["dms.directory"].search(
        [("parent_id", "=", root.id), ("name", "=like", "%\n%")]
    )
    partners = env["res.partner"].browse(folders.mapped("res_id")).exists()
    Setup._pan_rename_folders(partners)
