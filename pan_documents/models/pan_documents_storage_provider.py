# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The seam for a cloud drive (SharePoint, OneDrive, Google Drive).

A provider is a model that inherits `pan.documents.storage.provider` and
implements its four methods. A storage names it in `pan_provider_model`;
from then on every file created, renamed, changed or deleted in that
storage is passed to it. Odoo stays the source: the provider mirrors.

No provider ships here. `pan.documents.storage.provider.fake` is the test
double: it keeps the files in memory and records every call.
"""

from odoo import models


class PanDocumentsStorageProvider(models.AbstractModel):
    _name = "pan.documents.storage.provider"
    _description = "Documents cloud provider"

    def _upload(self, dms_file):
        """Put the file's current content at the provider.

        Called after a file is created and after its content changed.
        Return the provider's id for the file; it is kept on
        `dms_file.pan_remote_ref`.
        """
        raise NotImplementedError

    def _rename(self, dms_file, old_name):
        """The file was renamed from `old_name` to `dms_file.name`."""
        raise NotImplementedError

    def _delete(self, dms_file):
        """The file is about to be deleted in Odoo."""
        raise NotImplementedError

    def _list(self, directory):
        """What the provider holds for `directory`: a list of dicts with
        `name`, `size` and `remote_ref`. A sync compares this with Odoo."""
        raise NotImplementedError


# Kept per database, so two test runs in one process do not see each other.
_FAKE_STORE = {}


class PanDocumentsStorageProviderFake(models.AbstractModel):
    _name = "pan.documents.storage.provider.fake"
    _inherit = "pan.documents.storage.provider"
    _description = "Documents cloud provider (test double)"

    def _fake_state(self):
        return _FAKE_STORE.setdefault(
            self.env.cr.dbname, {"calls": [], "files": {}, "next": 1}
        )

    def _fake_reset(self):
        _FAKE_STORE.pop(self.env.cr.dbname, None)

    def _fake_calls(self):
        return list(self._fake_state()["calls"])

    def _upload(self, dms_file):
        state = self._fake_state()
        ref = dms_file.pan_remote_ref
        if not ref:
            ref = f"fake-{state['next']}"
            state["next"] += 1
        state["files"][ref] = {
            "name": dms_file.name,
            "size": dms_file.size,
            "directory_id": dms_file.directory_id.id,
            "remote_ref": ref,
        }
        state["calls"].append(("upload", dms_file.name))
        return ref

    def _rename(self, dms_file, old_name):
        state = self._fake_state()
        state["calls"].append(("rename", old_name, dms_file.name))
        if dms_file.pan_remote_ref in state["files"]:
            state["files"][dms_file.pan_remote_ref]["name"] = dms_file.name

    def _delete(self, dms_file):
        state = self._fake_state()
        state["calls"].append(("delete", dms_file.name))
        state["files"].pop(dms_file.pan_remote_ref, None)

    def _list(self, directory):
        return [
            {k: entry[k] for k in ("name", "size", "remote_ref")}
            for entry in self._fake_state()["files"].values()
            if entry["directory_id"] == directory.id
        ]
