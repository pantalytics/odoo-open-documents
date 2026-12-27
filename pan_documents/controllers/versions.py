# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import json

from odoo import http
from odoo.addons.pan_documents.models.dms_words import in_own_words
from odoo.exceptions import UserError
from odoo.http import request


class PanDocumentsVersions(http.Controller):
    @http.route(
        "/pan_documents/new_version", type="http", auth="user", methods=["POST"]
    )
    def new_version(self, ufile, file_id):
        """An upload on purpose over a file that is there. Answers as the upload
        of dms does."""
        dms_file = request.env["dms.file"].browse(int(file_id))
        answer = {"filename": ufile.filename}
        try:
            with request.env.cr.savepoint():
                dms_file.check_access("write")
                dms_file.write({"content": base64.b64encode(ufile.read())})
        except UserError as error:
            answer = {"error": in_own_words(request.env, str(error))}
        return request.make_response(json.dumps([answer]))
