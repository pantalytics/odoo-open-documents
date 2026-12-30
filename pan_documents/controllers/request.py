# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The page of somebody who is asked for a file."""

from odoo import http
from odoo.http import request


class PanDocumentsRequest(http.Controller):
    def _pan_page(self, one, **values):
        lang = one.partner_id.lang if request.env.user._is_public() else None
        if lang:
            request.update_context(lang=lang)
            one = one.with_context(lang=lang)
        values = {"document_request": one, "page_name": "pan_request", **values}
        response = request.render("pan_documents.portal_document_request", values)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @http.route(
        ["/documents/request/<int:request_id>/<string:token>"],
        type="http",
        auth="public",
        website=True,
        methods=["GET", "POST"],
        sitemap=False,
    )
    def pan_document_request(self, request_id, token, **kw):
        one = request.env["pan.documents.request"]._pan_of_link(request_id, token)
        if not one or not one._pan_link_runs():
            return self._pan_page(one.browse(), ended=True)
        if request.httprequest.method == "POST":
            upload = request.httprequest.files.get("ufile")
            limit = request.env["dms.file"]._get_binary_max_size() * 1024 * 1024
            content = b""
            if upload:
                content = upload.read(limit + 1) if limit > 0 else upload.read()
            why = one._pan_receive(upload and upload.filename, content)
            return self._pan_page(one, error=why, received=not why)
        return self._pan_page(one)
