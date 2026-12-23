# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import http
from odoo.addons.dms.controllers.portal import CustomerPortal
from odoo.http import request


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

    @http.route()
    def portal_my_dms_file_download(self, dms_file_id, access_token=None, **kw):
        """A link has nothing to download: go where it points."""
        dms_file = self._dms_check_access("dms.file", dms_file_id, access_token)
        if dms_file and dms_file.sudo().pan_url and not dms_file.content:
            return request.redirect(dms_file.sudo().pan_url, local=False)
        return super().portal_my_dms_file_download(
            dms_file_id, access_token=access_token, **kw
        )
