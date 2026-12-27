# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64

from ..hooks import post_init_hook, uninstall_hook
from .files_common import FilesCase


class TestFilesUninstall(FilesCase):
    def forget(self):
        """The columns and tables of this module go with it."""
        for model in ("dms.storage", "dms.directory", "dms.access.group"):
            self.env[model].search([]).pan_role = False
        self.env.flush_all()
        cr = self.env.cr
        for table in ("dms_file", "dms_directory"):
            cr.execute(
                f"UPDATE {table} SET pan_trash_date = NULL, pan_trashed_with_id = NULL"
            )
        cr.execute("UPDATE dms_file SET pan_trash_archived = NULL")
        cr.execute("UPDATE dms_directory SET pan_personal_user_id = NULL")
        cr.execute("UPDATE ir_attachment SET pan_left_documents = NULL")
        cr.execute("DELETE FROM pan_documents_version")
        self.env.invalidate_all()

    def test_there_and_back(self):
        staff = self.staff()
        folder = self.make_folder()
        below = self.make_folder("Below", folder)
        inside = self.make_file(below)
        inside.content = base64.b64encode(b"inside 2")
        kept, gone = self.make_folder("Kept"), None
        one = self.make_file(kept)
        gone = self.make_file(kept, "gone.txt")
        one.content = base64.b64encode(b"two")
        self.env["dms.file"].browse(one.id)._pan_make_shortcuts(self.desk)
        partner, offer = self.record_file()
        offer.content = base64.b64encode(b"offer 2")
        Mine = self.Directory.with_user(staff)
        mine = self.Directory.browse(Mine.pan_my_drive())
        partner2, left = self.record_file("left.txt")
        left.directory_id = kept
        gone.action_pan_trash()
        folder.action_pan_trash()

        uninstall_hook(self.env)
        managers = self.env["dms.access.group"].search([("pan_role", "=", "manager")])
        for one_folder in folder | below:
            self.assertTrue(one_folder.active)
            self.assertEqual(one_folder.complete_group_ids, managers)
        self.assertFalse(inside.active or gone.active)
        self.assertFalse(self.File.search([("pan_shortcut_id", "!=", False)]))
        earlier = kept.child_directory_ids
        self.assertEqual(self.text(earlier.file_ids), b"one")
        earlier = offer.directory_id.child_directory_ids
        self.assertEqual(self.text(earlier.file_ids), b"offer")
        self.assertFalse(earlier.complete_group_ids)
        self.assertFalse(earlier.file_ids.attachment_id)
        self.assertFalse(mine.with_user(self.boss()).has_access("read"))

        self.forget()
        post_init_hook(self.env)
        self.assertEqual(self.text(one.pan_version_ids), b"one")
        self.assertEqual(self.text(offer.pan_version_ids), b"offer")
        self.assertEqual(self.text(inside.pan_version_ids), b"one")
        self.assertFalse(kept.child_directory_ids | earlier.exists())
        self.assertFalse(folder.active or below.active or inside.active)
        self.assertTrue(gone.pan_trash_date and inside.pan_trash_date)
        self.assertEqual(
            self.File.search([("pan_shortcut_id", "=", one.id)]).directory_id, self.desk
        )
        self.assertEqual(Mine.pan_my_drive(), mine.id)
        partner2.action_pan_documents()
        self.assertFalse(self.folder_of(partner2).file_ids)
        folder.action_pan_restore()
        self.assertTrue(inside.active)
        self.assertTrue(below.inherit_group_ids and folder.inherit_group_ids)
        self.assertEqual(below.complete_group_ids, self.desk.complete_group_ids)

    def test_with_two_companies(self):
        """A folder in the trash goes to the storage of its company, closed."""
        other = self.env["res.company"].create({"name": "Second"})
        folder = self.make_folder(pan_company_id=other.id)
        inside = self.make_file(folder)
        self.assertEqual(folder.pan_company_id, other)
        folder.action_pan_trash()
        uninstall_hook(self.env)
        there = inside.directory_id
        self.assertNotEqual(there, folder)
        self.assertEqual(there.storage_id.company_id, other)
        self.assertEqual(there.complete_group_ids.mapped("pan_role"), ["manager"])
        self.assertFalse(inside.active)
        self.forget()
        post_init_hook(self.env)
        self.assertFalse(there.active)
        self.assertTrue(there.pan_trash_date)
        self.assertEqual(inside.pan_trashed_with_id, there)
