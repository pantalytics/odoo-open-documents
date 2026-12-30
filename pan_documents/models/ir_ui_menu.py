# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import hashlib

from odoo import api, models

OURS = "pan_documents,static/description/icon.png"
THEIRS = "dms,static/description/icon.png"
# The sha256 of every icon.png we shipped, the one of now last.
PICTURES = (
    "0e16c1efa7e049a9e108594f9aa0a86e7fa1e022dcaa0c56e7dfc3f9a444368a",
    "e7daf66d7e56b7ddb63d540bf8acd588bbf030e46193d4314240dd6fb416a672",
)


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    @api.model
    def _pan_documents_icon(self):
        """Our icon in the menu, if the menu is still there. Odoo keeps a copy of the
        picture, so an older one of ours is replaced too. What somebody chose or
        uploaded stays."""
        menu = self.env.ref("dms.main_menu_dms", raise_if_not_found=False)
        if menu and menu._pan_documents_picture() in ("theirs", "old"):
            menu.web_icon = OURS

    def _pan_documents_picture(self):
        """Whose picture the menu shows: "theirs", "old" or "ours", else False."""
        stored = base64.b64decode(self.web_icon_data or b"")
        if self.web_icon == THEIRS:
            icon = base64.b64decode(self._compute_web_icon_data(THEIRS) or b"")
            return stored in (b"", icon) and "theirs"
        if self.web_icon == OURS:
            picture = hashlib.sha256(stored).hexdigest()
            if picture in PICTURES:
                return "ours" if picture == PICTURES[-1] else "old"
        return False
