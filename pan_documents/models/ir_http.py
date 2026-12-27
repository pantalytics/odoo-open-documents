# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models
from odoo.tools.translate import code_translations


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    def session_info(self):
        """The largest file dms takes, so a larger one is not sent for nothing."""
        info = super().session_info()
        if self.env.user._is_internal():
            info["pan_documents_max_mb"] = self.env["dms.file"]._get_binary_max_size()
            info["pan_documents_user"] = self.env.user.has_group("dms.group_dms_user")
        return info

    @api.model
    def _get_translations_for_webclient(self, modules, lang):
        """What the scripts of dms say, in our words.

        The web client looks in the words of the module itself first, then in one
        list of all modules, where the last one wins: Accounting says "Upload".
        """
        modules, params = super()._get_translations_for_webclient(modules, lang)
        if "dms" in modules:
            ours = code_translations.get_web_translations("pan_documents", lang)
            modules["dms"] = {
                "messages": (*modules["dms"]["messages"], *ours["messages"])
            }
        return modules, params
