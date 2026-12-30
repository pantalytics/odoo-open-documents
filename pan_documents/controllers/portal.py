# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import http
from odoo.addons.dms.controllers.portal import CustomerPortal
from odoo.http import content_disposition, request


class PanDocumentsPortal(CustomerPortal):
    def _get_files(self, access_token, dms_directory_id, *args, **kwargs):
        """The page of a shared folder leaves out the files in it that the
        link does not open."""
        files = super()._get_files(access_token, dms_directory_id, *args, **kwargs)
        if files.env.su:
            files = files.filtered(lambda f: f.check_access_token(access_token))
        return files

    def _get_directories(self, access_token, dms_directory_id, *args, **kwargs):
        """Nor does it name the folders in it that the link does not open."""
        folders, res = super()._get_directories(
            access_token, dms_directory_id, *args, **kwargs
        )
        if folders.env.su:
            folders = folders.filtered(lambda f: f.check_access_token(access_token))
        return folders, res

    def _searchbar_data(self, filterby, sortby):
        """dms sorts by name only; an address with anything else is no error."""
        filterby, inputs, sortings, order, sortby = super()._searchbar_data(
            filterby, "name"
        )
        # In the language of the reader: dms has only its own.
        inputs["name"]["label"] = request.env._("Name")
        sortings["name"]["label"] = request.env._("Name")
        return filterby, inputs, sortings, order, sortby

    @http.route()
    def portal_my_dms_file_download(self, dms_file_id, access_token=None, **kw):
        """A link has nothing to download: go where it points. An empty file
        is a download of nothing."""
        dms_file = self._dms_check_access("dms.file", dms_file_id, access_token)
        # Whoever is past the line above can open it.
        if dms_file and not dms_file.sudo().content:
            if dms_file.sudo().pan_url:
                return request.redirect(dms_file.sudo().pan_url, local=False)
            headers = [
                ("Content-Type", "application/octet-stream"),
                ("Content-Disposition", content_disposition(dms_file.name)),
            ]
            return request.make_response(b"", headers)
        return super().portal_my_dms_file_download(
            dms_file_id, access_token=access_token, **kw
        )
