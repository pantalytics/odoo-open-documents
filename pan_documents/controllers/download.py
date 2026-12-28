# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Several files, or a folder with all below it, as one zip."""

import tempfile
import zipfile

from werkzeug.wsgi import wrap_file

from odoo import http
from odoo.addons.dms.controllers.portal import CustomerPortal
from odoo.exceptions import UserError
from odoo.http import content_disposition, request


def zip_response(name, entries):
    """`entries`: what dms.file._pan_zip_entries gives. On disk above 10 MB."""
    out = tempfile.SpooledTemporaryFile(max_size=10 * 1024 * 1024)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, dms_file in entries:
            if dms_file is None:
                archive.writestr(f"{path}/", b"")
                continue
            archive.writestr(path, dms_file._pan_zip_content())
            dms_file.invalidate_recordset(["content"])
    size = out.tell()
    out.seek(0)
    headers = [
        ("Content-Type", "application/zip"),
        ("X-Content-Type-Options", "nosniff"),
        ("Content-Length", str(size)),
        ("Content-Disposition", content_disposition(f"{name}.zip")),
    ]
    response = request.make_response(
        wrap_file(request.httprequest.environ, out), headers
    )
    response.direct_passthrough = True
    response.call_on_close(out.close)
    return response


class PanDocumentsDownload(CustomerPortal):
    @http.route("/pan_documents/zip", type="http", auth="user", methods=["POST"])
    def pan_documents_zip(self, file_ids="", **kw):
        files = request.env["dms.file"].browse(
            [int(one) for one in file_ids.split(",") if one.isdigit()]
        )
        entries = files.exists()._pan_zip_entries()
        return zip_response(request.env._("Documents"), entries)

    @http.route(
        "/pan_documents/zip/<int:folder_id>",
        type="http",
        auth="user",
        methods=["GET"],
        readonly=True,
    )
    def pan_documents_zip_folder(self, folder_id, **kw):
        folder = request.env["dms.directory"].browse(folder_id).exists()
        if not folder:
            return request.not_found()
        entries = request.env["dms.file"]._pan_zip_entries(folder)
        return zip_response(folder.name, entries)

    @http.route(
        "/my/dms/directory/<int:dms_directory_id>/zip",
        type="http",
        auth="public",
        website=True,
        methods=["GET"],
    )
    def portal_my_dms_directory_zip(self, dms_directory_id, access_token=None, **kw):
        """What the page of this folder shows, and the pages of the folders in it."""
        _folders, top = self._get_directories(
            access_token, dms_directory_id, None, "name", "name asc"
        )
        if not top:
            return request.redirect("/" if access_token else "/my")
        found, todo = [], [("", dms_directory_id)]
        seen = set()
        while todo:
            path, folder_id = todo.pop(0)
            if folder_id in seen:
                continue
            seen.add(folder_id)
            folders, _res = self._get_directories(
                access_token, folder_id, None, "name", "name asc"
            )
            files = self._get_files(access_token, folder_id, None, "name", "name asc")
            found.append((path, folders, files))
            todo += [(f"{path}/{f.id}", f.id) for f in folders]
        # Its own session values: the pages keep the ones of the page itself.
        folders = found[0][1].union(*(one[1] for one in found))
        files = found[0][2].union(*(one[2] for one in found))
        try:
            entries = files._pan_zip_layout(top, folders, files)
        except UserError as error:
            return request.make_response(
                str(error), [("Content-Type", "text/plain; charset=utf-8")], status=413
            )
        return zip_response(top.sudo().name, entries)
