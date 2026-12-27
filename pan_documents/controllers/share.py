# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""What is shared, in the portal and behind a link."""

from odoo import http
from odoo.fields import Domain
from odoo.http import request

from .download import PanDocumentsDownload
from .portal import PanDocumentsPortal

SHARED_MODELS = ("dms.directory", "dms.file")


class PanDocumentsShare(PanDocumentsPortal, PanDocumentsDownload):
    # -- what is shared with me --------------------------------------------

    def _pan_shared_files(self):
        """The files that are shared themselves, in folders one cannot open."""
        files = request.env["dms.file"].search(
            [("pan_shared_with_me", "=", True), ("is_hidden", "=", False)]
        )
        folders = files.sudo().directory_id.sudo(False)._filtered_access("read")
        return files.filtered(lambda f: f.sudo().directory_id.id not in folders.ids)

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        if "dms_directory_count" in counters:
            values["dms_directory_count"] += len(self._pan_shared_files())
        return values

    @http.route()
    def portal_my_dms(self, search=None, search_in="name", **kw):
        response = super().portal_my_dms(search=search, search_in=search_in, **kw)
        files = self._pan_shared_files()
        if search and search_in == "name":
            files = files.filtered_domain(Domain("name", "ilike", search))
        response.qcontext["dms_files"] = files.sorted("name")
        return response

    # -- the password of a link --------------------------------------------

    def _pan_shared_by(self, access_token):
        """The file or folder this is the link of, while it runs."""
        if access_token and "\0" not in access_token:
            for model in SHARED_MODELS:
                shared = request.env[model].sudo()
                shared = shared.search([("access_token", "=", access_token)], limit=1)
                if shared and shared._pan_link_runs():
                    return shared
        return None

    def _pan_locked_link(self, access_token):
        """The same, when it still asks for its password."""
        shared = self._pan_shared_by(access_token)
        return shared if shared and shared._pan_link_locked() else None

    def _pan_password_page(self, access_token, wrong=False):
        response = request.render(
            "pan_documents.portal_link_password",
            {"access_token": access_token, "wrong": wrong, "page_name": "pan_password"},
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @http.route(
        ["/my/dms/unlock"], type="http", auth="public", website=True, methods=["POST"]
    )
    def pan_unlock_link(self, access_token=None, password=None, **kw):
        shared = self._pan_shared_by(access_token)
        if not shared:
            return self._pan_ended_page()
        if shared._pan_link_locked() and not shared._pan_try_password(password):
            return self._pan_password_page(access_token, wrong=True)
        return request.redirect(f"{shared.access_url}?access_token={access_token}")

    # -- a link that opens nothing -----------------------------------------

    def _pan_ended_page(self):
        """The same for a link that ended, a wrong one and something that never was:
        what is there is not told."""
        values = {"ended": True, "page_name": "pan_request"}
        response = request.render("pan_documents.portal_document_request", values)
        response.status_code = 404
        response.headers["Cache-Control"] = "no-store"
        return response

    def _pan_not_open(self, model, res_id, access_token=None):
        """What a visitor gets who cannot open this, or None when they can. Odoo's
        own page for it has the names of the model and of the groups."""
        item = request.env[model].browse(res_id)
        there = item.sudo().exists().filtered(lambda one: not one.pan_trash_date)
        if access_token:
            opens = there and there.check_access_token(access_token)
            return None if opens else self._pan_ended_page()
        if there and item.has_access("read"):
            return None
        return request.redirect("/my")

    # -- pages -------------------------------------------------------------

    def _dms_check_access(self, model, res_id, access_token=None):
        item = super()._dms_check_access(model, res_id, access_token)
        if item and item.sudo().pan_trash_date:
            return False
        if item:
            item._pan_visited(access_token)
        return item

    def _get_files(self, access_token, dms_directory_id, *args, **kwargs):
        """Without the places of files that did not come yet."""
        files = super()._get_files(access_token, dms_directory_id, *args, **kwargs)
        return files.filtered(lambda f: not f.sudo().pan_requested)

    @http.route()
    def portal_my_dms_directory(self, dms_directory_id=False, access_token=None, **kw):
        if self._pan_locked_link(access_token):
            return self._pan_password_page(access_token)
        closed = self._pan_not_open("dms.directory", dms_directory_id, access_token)
        if closed:
            return closed
        response = super().portal_my_dms_directory(
            dms_directory_id=dms_directory_id, access_token=access_token, **kw
        )
        if getattr(response, "qcontext", None):
            folder = request.env["dms.directory"].browse(dms_directory_id)
            response.qcontext.update(
                pan_may_upload=bool(folder._pan_upload_right(access_token)),
                pan_uploaded=request.session.pop("pan_documents_uploaded", None),
            )
        return response

    @http.route()
    def portal_my_dms_file_download(self, dms_file_id, access_token=None, **kw):
        if self._pan_locked_link(access_token):
            return self._pan_password_page(access_token)
        closed = self._pan_not_open("dms.file", dms_file_id, access_token)
        if closed:
            return closed
        return super().portal_my_dms_file_download(
            dms_file_id, access_token=access_token, **kw
        )

    @http.route()
    def portal_my_dms_directory_zip(self, dms_directory_id, access_token=None, **kw):
        if self._pan_locked_link(access_token):
            return self._pan_password_page(access_token)
        closed = self._pan_not_open("dms.directory", dms_directory_id, access_token)
        if closed:
            return closed
        return super().portal_my_dms_directory_zip(
            dms_directory_id, access_token=access_token, **kw
        )

    @http.route(
        ["/my/dms/directory/<int:dms_directory_id>/upload"],
        type="http",
        auth="public",
        website=True,
        methods=["POST"],
    )
    def pan_upload(self, dms_directory_id, access_token=None, **kw):
        if self._pan_locked_link(access_token):
            return self._pan_password_page(access_token)
        closed = self._pan_not_open("dms.directory", dms_directory_id, access_token)
        if closed:
            return closed
        folder = request.env["dms.directory"].browse(dms_directory_id)
        right = folder._pan_upload_right(access_token)
        if not right:
            return request.redirect("/" if access_token else "/my")
        added, left = folder._pan_take_upload(
            right, request.httprequest.files.getlist("ufile")
        )
        request.session["pan_documents_uploaded"] = {
            "count": len(added),
            "left": [f"{name}: {why}" for name, why in left],
        }
        url = f"/my/dms/directory/{dms_directory_id}"
        if access_token:
            url += f"?access_token={access_token}"
        return request.redirect(url)
