# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64

from odoo.exceptions import ValidationError

from .common import DocumentsCase

FAKE = "pan.documents.storage.provider.fake"


class TestStorageProvider(DocumentsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.fake = cls.env[FAKE]
        cls.storages = cls.env["dms.storage"].search([("pan_role", "!=", False)])

    def setUp(self):
        super().setUp()
        self.fake._fake_reset()
        self.addCleanup(self.fake._fake_reset)
        self.storages.pan_provider_model = FAKE

    def test_a_chatter_file_is_uploaded_renamed_and_deleted(self):
        partner = self.company()
        partner.message_post(body="x", attachments=[("quote.txt", b"v1")])
        dms_file = self.File.search([("directory_id", "=", self.folder_of(partner).id)])
        self.assertEqual(self.fake._fake_calls(), [("upload", "quote.txt")])
        self.assertTrue(dms_file.pan_remote_ref)
        self.assertEqual(
            self.fake._list(dms_file.directory_id),
            [{"name": "quote.txt", "size": 2, "remote_ref": dms_file.pan_remote_ref}],
        )
        dms_file.name = "quote-final.txt"
        dms_file.unlink()
        self.assertEqual(
            self.fake._fake_calls(),
            [
                ("upload", "quote.txt"),
                ("rename", "quote.txt", "quote-final.txt"),
                ("delete", "quote-final.txt"),
            ],
        )
        self.assertEqual(self.fake._list(self.folder_of(partner)), [])

    def test_a_company_file_and_a_new_version(self):
        dms_file = self.File.create(
            {
                "name": "policy.txt",
                "directory_id": self.folder("purchases").id,
                "content": base64.b64encode(b"v1"),
            }
        )
        ref = dms_file.pan_remote_ref
        dms_file.content = base64.b64encode(b"version 2")
        self.assertEqual(
            self.fake._fake_calls(),
            [("upload", "policy.txt"), ("upload", "policy.txt")],
        )
        self.assertEqual(dms_file.pan_remote_ref, ref)
        self.assertEqual(self.fake._list(dms_file.directory_id)[0]["size"], 9)

    def test_no_provider_no_calls(self):
        self.storages.pan_provider_model = False
        self.company().message_post(body="x", attachments=[("a.txt", b"a")])
        self.assertEqual(self.fake._fake_calls(), [])

    def test_only_a_provider_can_be_named(self):
        with self.assertRaises(ValidationError):
            self.storages[:1].pan_provider_model = "res.partner"

    def test_the_seam_itself_is_abstract(self):
        with self.assertRaises(NotImplementedError):
            self.env["pan.documents.storage.provider"]._upload(self.File)
