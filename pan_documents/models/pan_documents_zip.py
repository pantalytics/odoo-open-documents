# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models
from odoo.exceptions import UserError

from .dms_file import numbered_name

MAX_MB = "pan_documents.zip_max_mb"
MAX_FILES = 10000


class DmsFile(models.Model):
    _inherit = "dms.file"

    @api.model
    def pan_zip_check(self, file_ids, folder_id=False):
        """Says in words why there will be no zip, before the browser asks for it."""
        folder = self.env["dms.directory"].browse(folder_id or [])
        self.browse(file_ids)._pan_zip_entries(folder)
        return True

    def _pan_zip_entries(self, folder=None):
        """[(path in the zip, file or None for an empty folder)] of these files, or
        of `folder` with what is below it: what the user may read."""
        if not folder:
            self.check_access("read")
            return self._pan_zip_layout(self.env["dms.directory"], None, self)
        folder.check_access("read")
        below = [("id", "child_of", folder.id), ("is_hidden", "=", False)]
        folders = folder.search(below)
        files = self.search(
            [("directory_id", "in", folders.ids), ("is_hidden", "=", False)]
        )
        return self._pan_zip_layout(folder, folders - folder, files)

    @api.model
    def _pan_zip_layout(self, top, folders, files):
        # The place of a file somebody was asked for has nothing in it yet.
        files = files.filtered(lambda one: not one.pan_requested)
        self._pan_zip_limits(files)
        clean = self.env["pan.documents.setup"]._pan_clean_name
        taken = {}

        def free(place, name, default):
            """A name of its own in the zip, also where A and a are the same."""
            used = taken.setdefault(place, set())
            name = clean(name.replace("\\", "-").replace(":", "-"), default)
            new = numbered_name(name, used)
            while new.lower() in used:
                used.add(new)
                new = numbered_name(name, used)
            used |= {new, new.lower()}
            return f"{place}{new}"

        places = {top.id: ""} if top else {}
        entries = []
        for one in (folders or self.env["dms.directory"]).sudo().sorted("parent_path"):
            # Below a folder this reader cannot see: that one is not named.
            above = one.parent_id
            while above and above.id not in places:
                above = above.parent_id
            path = free(places.get(above.id, ""), one.name, str(one.id))
            places[one.id] = f"{path}/"
            entries.append((path, None))
        full = set()
        for one in files:
            place = places.get(one.sudo().directory_id.id, "")
            name = f"{one.name}.url" if one.pan_url and not one.size else one.name
            entries.append((free(place, name, "file"), one))
            full.add(place)
        return [
            (path, one)
            for path, one in entries
            if one is not None or not any(p.startswith(f"{path}/") for p in full)
        ]

    @api.model
    def _pan_zip_limits(self, files):
        if not files:
            raise UserError(self.env._("There are no files to download."))
        try:
            limit = int(self.env["ir.config_parameter"].sudo().get_param(MAX_MB, 1000))
        except ValueError:
            limit = 1000
        size = files._pan_zip_size() / 1024 / 1024
        if len(files) > MAX_FILES or size > limit:
            raise UserError(
                self.env._(
                    "This is %(count)s files and %(size)s MB. One download is at most "
                    "%(limit)s MB: choose a folder below it, or fewer files.",
                    count=len(files),
                    size=round(size),
                    limit=limit,
                )
            )

    def _pan_zip_size(self):
        return sum(self.sudo().mapped("size"))

    def _pan_zip_content(self):
        self.ensure_one()
        if self.pan_url and not self.size:
            return f"[InternetShortcut]\r\nURL={self.pan_url}\r\n".encode()
        return self._pan_bytes()


class DmsDirectory(models.Model):
    _inherit = "dms.directory"

    def action_pan_download_zip(self):
        self.ensure_one()
        self.env["dms.file"]._pan_zip_entries(self)
        return {
            "type": "ir.actions.act_url",
            "url": f"/pan_documents/zip/{self.id}",
            "target": "download",
        }
