# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import io
import zipfile

from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, tagged

from ..models.pan_documents_zip import MAX_MB
from .common import DocumentsCase


@tagged("post_install", "-at_install")
class TestZip(HttpCase, DocumentsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        root = cls.Directory.search([("pan_role", "=", "company")])
        cls.top = cls.Directory.create({"name": "Handover", "parent_id": root.id})
        cls.sub = cls.Directory.create({"name": "Photos", "parent_id": cls.top.id})
        cls.board = cls.env["dms.access.group"].create({"name": "Board"})
        cls.clerk = cls.user(cls, "clerk", "base.group_user,dms.group_dms_user")
        cls.one = cls.file(cls, "one.txt", cls.top)
        cls.two = cls.file(cls, "one.txt", cls.sub, b"two")
        cls.closed = cls.file(
            cls, "secret.txt", cls.sub, pan_access_group_ids=cls.board.ids
        )

    def file(self, name, folder, content=b"one", **values):
        return self.File.create(
            dict(
                values,
                name=name,
                directory_id=folder.id,
                content=base64.b64encode(content),
            )
        )

    def unzip(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "application/zip")
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            return {name: archive.read(name) for name in archive.namelist()}

    def test_folder_has_what_the_user_may_read(self):
        self.authenticate("clerk", "clerk")
        found = self.unzip(self.url_open(f"/pan_documents/zip/{self.top.id}"))
        self.assertEqual(found, {"one.txt": b"one", "Photos/one.txt": b"two"})

    def test_chosen_files(self):
        entries = (self.one | self.two)._pan_zip_entries()
        self.assertEqual([path for path, _f in entries], ["one.txt", "one(1).txt"])
        with self.assertRaises(AccessError):
            self.closed.with_user(self.clerk)._pan_zip_entries()
        with self.assertRaises(AccessError):
            self.File.with_user(self.clerk).pan_zip_check(self.closed.ids)

    def test_limit_in_words(self):
        self.env["ir.config_parameter"].set_param(MAX_MB, "-1")
        with self.assertRaisesRegex(UserError, "At most|at most"):
            self.File.pan_zip_check(self.one.ids)

    def test_nothing_to_download(self):
        empty = self.Directory.create({"name": "Empty", "parent_id": self.top.id})
        with self.assertRaises(UserError):
            empty.action_pan_download_zip()

    def test_names_that_climb(self):
        link = self.File.create(
            {
                "name": "Site",
                "directory_id": self.top.id,
                "pan_url": "https://example.com",
            }
        )
        paths = [path for path, _f in link._pan_zip_entries()]
        self.assertEqual(paths, ["Site.url"])
        for path, _f in self.File._pan_zip_entries(self.top):
            self.assertFalse(path.startswith(("/", ".")))

    def test_shared_folder(self):
        self.top._portal_ensure_token()
        url = f"/my/dms/directory/{self.top.id}/zip?access_token="
        found = self.unzip(self.url_open(url + self.top.access_token))
        self.assertEqual(found, {"one.txt": b"one", "Photos/one.txt": b"two"})
        response = self.url_open(url + "wrong", allow_redirects=False)
        self.assertNotEqual(response.status_code, 200)
        page = self.url_open(
            f"/my/dms/directory/{self.top.id}?access_token={self.top.access_token}"
        )
        self.assertIn("Download All", page.text)
        self.assertNotIn("secret.txt", page.text)
