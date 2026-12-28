# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Download All, and what else a file has on its screen, for who has it by a share."""

import base64
import io
import zipfile
from datetime import timedelta

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.fields import Command

from .test_link_upload import LinkUploadCase


class TestShareZip(LinkUploadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.board = cls.File.create(
            {
                "name": "Board.txt",
                "directory_id": cls.sub.id,
                "content": base64.b64encode(b"board"),
                "pan_access_group_ids": [Command.set(cls.few.ids)],
            }
        )
        cls.everything = {"Team.txt", "Sub/Sub.txt"}

    def zipped(self, folder, key=None, portal=True):
        """The names in the zip, or None when there is none."""
        self.env.flush_all()
        url = f"/my/dms/directory/{folder.id}/zip" + (
            f"?access_token={key}" if key else ""
        )
        got = self.url_open(url if portal else f"/pan_documents/zip/{folder.id}")
        if got.headers.get("Content-Type") != "application/zip":
            return None
        with zipfile.ZipFile(io.BytesIO(got.content)) as archive:
            return set(archive.namelist())

    def test_by_the_link(self):
        for upload in (False, True):
            key = self.general(self.top, link=True, upload=upload)
            self.assertEqual(self.zipped(self.top, key), self.everything)
            self.assertIn("Download All", self.url_open(self.path(self.top, key)).text)
            self.assertIsNone(self.zipped(self.secret, key))
            self.assertIsNone(self.zipped(self.top.parent_id, key))
        self.top.pan_link_until = fields.Date.today() - timedelta(days=1)
        self.assertIsNone(self.zipped(self.top, key))
        self.top.pan_link_until = False
        self.general(self.top, link=False)
        self.assertIsNone(self.zipped(self.top, key))

    def test_not_before_the_password(self):
        key = self.general(self.top, link=True, password="secret")
        self.assertIsNone(self.zipped(self.top, key))
        page = self.url_open(f"/my/dms/directory/{self.top.id}/zip?access_token={key}")
        self.assertIn("pan_password", page.text)
        self.url_open(
            "/my/dms/unlock",
            data={
                "csrf_token": self.csrf(page),
                "access_token": key,
                "password": "secret",
            },
        )
        self.assertEqual(self.zipped(self.top, key), self.everything)

    def test_by_a_personal_link(self):
        until = fields.Datetime.now() + timedelta(hours=1)
        key = self.share(self.top, self.guest, until=until)._pan_url()
        key = key.partition("access_token=")[2]
        self.assertEqual(self.zipped(self.top, key), self.everything)
        with freeze_time(until + timedelta(minutes=1)):
            self.assertIsNone(self.zipped(self.top, key))

    def test_with_a_login(self):
        until = fields.Datetime.now() + timedelta(hours=1)
        for user, role in ((self.portal, "view"), (self.other, "edit")):
            row = self.share(self.top, user, role, until)
            self.authenticate(user.login, user.login)
            roads = {True, user == self.portal}
            for portal in roads:
                self.assertEqual(self.zipped(self.top, portal=portal), self.everything)
                self.assertIsNone(self.zipped(self.secret, portal=portal))
            row.expiration_date = fields.Datetime.now() - timedelta(minutes=1)
            for portal in roads:
                self.assertIsNone(self.zipped(self.top, portal=portal))
            with self.assertRaises(AccessError):
                self.top.with_user(user).action_pan_download_zip()

    def test_files_that_are_shared_themselves(self):
        self.share(self.file, self.other)
        mine = self.file.with_user(self.other)
        self.assertTrue(mine.pan_zip_check(mine.ids))
        with self.assertRaises(AccessError):
            mine.pan_zip_check((self.file | self.files[self.sub]).ids)
        self.assertEqual(mine.path_names, "Team.txt")
        self.assertNotIn('"dms.directory"', mine.path_json)
        self.assertIn("/Team/Team.txt", self.file.with_user(self.editor).path_names)
        self.assertEqual(
            mine.pan_file_actions(mine.ids),
            {"actions": [], "pdf": False, "trash": False},
        )

    def test_not_the_place_of_what_did_not_come(self):
        request = self.env["pan.documents.request"].with_user(self.editor)
        request = request.create(
            {
                "name": "Contract",
                "partner_id": self.guest.id,
                "directory_id": self.top.id,
            }
        )
        request.action_send()
        key = self.general(self.top, link=True)
        self.assertEqual(self.zipped(self.top, key), self.everything)
        entries = self.File.with_user(self.editor)._pan_zip_entries(self.top)
        self.assertNotIn("Contract", [path for path, _file in entries])
        with self.assertRaises(UserError):
            self.File.with_user(self.editor).pan_zip_check(request.file_id.ids)
