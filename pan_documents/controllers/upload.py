# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import json

from odoo import http
from odoo.addons.dms.controllers.main import OnboardingController
from odoo.addons.pan_documents.models.dms_words import in_own_words
from odoo.http import request


class PanDocumentsUpload(OnboardingController):
    @http.route()
    def upload_dms_file(self, ufile, directory_id, callback=None):
        """A second scan.pdf goes in as scan(1).pdf, as one by mail does."""
        request.update_context(pan_free_names=True, pan_upload=True)
        answer = super().upload_dms_file(ufile, directory_id, callback=callback)
        if callback:
            return answer
        files = json.loads(answer.get_data(as_text=True))
        for one in files:
            if one.get("error"):
                one["error"] = in_own_words(request.env, one["error"])
        answer.set_data(json.dumps(files))
        return answer
