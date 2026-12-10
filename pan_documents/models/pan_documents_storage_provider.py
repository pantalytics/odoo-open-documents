# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The seam for a cloud drive (SharePoint, OneDrive, Google Drive).

A provider is a model that inherits `pan.documents.storage.provider` and
implements its five methods. A storage names it in `pan_provider_model`;
from then on every file created, renamed, moved, changed or deleted in that
storage is passed to it. Odoo stays the source: the provider mirrors.

The contract on transactions. A call runs inside the user's transaction, in
a savepoint: an exception is logged, kept on the file (`pan_sync_error`)
and does not stop the user's action. The transaction can still roll back
after the call returned, so a provider must not change the remote drive
there and then. It queues the change (`self.env.cr.postcommit.add`, or a
queue job carrying the file id and the remote ref) and sends it once Odoo
committed; a failure then is recorded on the file, not raised. The fake
below changes its in-memory drive at once, which is all a test needs.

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

    def _move(self, dms_file, old_directory):
        """The file moved from `old_directory` to `dms_file.directory_id`,
        both in storages of this provider. A move to a storage with another
        provider (or none) is a `_delete` here and an `_upload` there."""
        raise NotImplementedError

    def _delete(self, dms_file):
        """The file is about to be deleted in Odoo, or left this provider."""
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
            self.env.cr.dbname,
            {"calls": [], "files": {}, "next": 1, "fail": False},
        )

    def _fake_fail(self, fail=True):
        """From now on every call raises, the way a drive that is down does."""
        self._fake_state()["fail"] = fail

    def _fake_call(self, *call):
        state = self._fake_state()
        state["calls"].append(call)
        if state["fail"]:
            raise ConnectionError("the fake drive is down")
        return state

    def _fake_reset(self):
        _FAKE_STORE.pop(self.env.cr.dbname, None)

    def _fake_calls(self):
        return list(self._fake_state()["calls"])

    def _upload(self, dms_file):
        state = self._fake_call("upload", dms_file.name)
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
        return ref

    def _rename(self, dms_file, old_name):
        state = self._fake_call("rename", old_name, dms_file.name)
        if dms_file.pan_remote_ref in state["files"]:
            state["files"][dms_file.pan_remote_ref]["name"] = dms_file.name

    def _move(self, dms_file, old_directory):
        state = self._fake_call(
            "move", dms_file.name, old_directory.name, dms_file.directory_id.name
        )
        if dms_file.pan_remote_ref in state["files"]:
            entry = state["files"][dms_file.pan_remote_ref]
            entry["directory_id"] = dms_file.directory_id.id

    def _delete(self, dms_file):
        state = self._fake_call("delete", dms_file.name)
        state["files"].pop(dms_file.pan_remote_ref, None)

    def _list(self, directory):
        return [
            {k: entry[k] for k in ("name", "size", "remote_ref")}
            for entry in self._fake_state()["files"].values()
            if entry["directory_id"] == directory.id
        ]
