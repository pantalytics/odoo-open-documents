# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    @api.model
    def _pan_documents_icon(self):
        """Our icon in the menu, if the menu is still there."""
        menu = self.env.ref("dms.main_menu_dms", raise_if_not_found=False)
        if menu and menu.web_icon == "dms,static/description/icon.png":
            menu.web_icon = "pan_documents,static/description/icon.png"
