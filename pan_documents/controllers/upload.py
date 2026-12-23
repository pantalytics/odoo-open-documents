# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import http
from odoo.addons.dms.controllers.main import OnboardingController
from odoo.http import request


class PanDocumentsUpload(OnboardingController):
    @http.route()
    def upload_dms_file(self, ufile, directory_id, callback=None):
        """A second scan.pdf goes in as scan(1).pdf, as one by mail does."""
        request.update_context(pan_free_names=True, pan_upload=True)
        return super().upload_dms_file(ufile, directory_id, callback=callback)
