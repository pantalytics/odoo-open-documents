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

    def company_file(self, name="move-me.txt", folder="inbox"):
        return self.File.create(
            {
                "name": name,
                "directory_id": self.folder(folder).id,
                "content": base64.b64encode(b"moving"),
            }
        )

    def test_a_move_between_folders_is_told(self):
        dms_file = self.company_file()
        inbox, purchases = self.folder("inbox"), self.folder("purchases")
        dms_file.directory_id = purchases
        self.assertEqual(
            self.fake._fake_calls(),
            [("upload", "move-me.txt"), ("move", "move-me.txt", "Inbox", "Purchases")],
        )
        self.assertEqual(self.fake._list(inbox), [])
        self.assertEqual(
            [f["remote_ref"] for f in self.fake._list(purchases)],
            [dms_file.pan_remote_ref],
        )

    def test_a_move_to_a_storage_without_a_provider(self):
        plain = self.env["dms.storage"].create({"name": "Plain", "save_type": "file"})
        elsewhere = self.Directory.create(
            {"name": "Elsewhere", "is_root_directory": True, "storage_id": plain.id}
        )
        dms_file = self.company_file()
        inbox = dms_file.directory_id
        dms_file.directory_id = elsewhere
        self.assertEqual(
            self.fake._fake_calls(),
            [("upload", "move-me.txt"), ("delete", "move-me.txt")],
        )
        self.assertFalse(dms_file.pan_remote_ref)
        self.assertEqual(self.fake._list(inbox), [])
        # And back: the provider gets the file again.
        dms_file.directory_id = inbox
        self.assertEqual(self.fake._fake_calls()[-1], ("upload", "move-me.txt"))
        self.assertEqual(
            [f["remote_ref"] for f in self.fake._list(inbox)],
            [dms_file.pan_remote_ref],
        )
        self.assertEqual(self.fake._list(elsewhere), [])

    def test_a_drive_that_is_down_does_not_stop_the_chatter(self):
        self.fake._fake_fail()
        partner = self.company()
        with self.assertLogs("odoo.addons.pan_documents.models.dms_file", "ERROR"):
            message = partner.message_post(body="x", attachments=[("down.txt", b"d")])
        self.assertTrue(message)
        dms_file = self.File.search([("directory_id", "=", self.folder_of(partner).id)])
        self.assertEqual(dms_file.name, "down.txt")
        self.assertIn("the fake drive is down", dms_file.pan_sync_error)
        self.assertFalse(dms_file.pan_remote_ref)
        self.fake._fake_fail(False)
        dms_file.content = base64.b64encode(b"again")
        self.assertFalse(dms_file.pan_sync_error)
        self.assertTrue(dms_file.pan_remote_ref)
