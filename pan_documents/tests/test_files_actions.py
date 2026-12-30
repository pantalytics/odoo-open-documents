# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError, UserError

from .files_common import FilesCase


class TestFilesActions(FilesCase):
    def choose(self, records, method, folder):
        action = getattr(records, method)()
        Wizard = records.env[action["res_model"]].with_context(**action["context"])
        return Wizard.create({"directory_id": folder.id}).process()

    def shortcut(self, dms_file, folder):
        self.choose(dms_file, "action_pan_shortcut", folder)
        return self.File.search(
            [("pan_shortcut_id", "=", dms_file.id), ("directory_id", "=", folder.id)]
        )

    # -- move, duplicate, rename -------------------------------------------

    def test_move(self):
        here, there = self.make_folder(), self.make_folder("There")
        one, two = self.make_file(here), self.make_file(here, "b.txt")
        self.make_file(there)
        self.choose(one | two, "action_pan_move", there)
        self.assertEqual((one | two).directory_id, there)
        self.assertEqual((one.name, two.name), ("a(1).txt", "b.txt"))
        self.choose(here, "action_pan_move", there)
        self.assertEqual(here.parent_id, there)

    def test_the_move_of_dms(self):
        partner, one = self.record_file()
        action = self.File.with_context(active_ids=one.ids)
        action = action.action_wizard_dms_file_move()
        self.assertEqual(action["context"]["default_pan_action"], "move")

    def test_move_asks_for_the_right(self):
        staff = self.staff()
        shut = self.setup._pan_personal_folder(self.boss(), make=True)
        one = self.make_file(self.make_folder())
        with self.assertRaises(AccessError):
            self.choose(one.with_user(staff), "action_pan_move", shut)

    def test_duplicate(self):
        here, there = self.make_folder(), self.make_folder("There")
        one = self.make_file(here)
        self.choose(one, "action_pan_duplicate", here)
        self.choose(one, "action_pan_duplicate", there)
        self.assertEqual(sorted(here.file_ids.mapped("name")), ["a(1).txt", "a.txt"])
        self.assertEqual(self.text(there.file_ids), b"one")
        self.choose(here, "action_pan_duplicate", there)
        self.assertEqual(there.child_directory_ids.count_files, 2)

    def test_rename_a_file_of_a_record(self):
        """C25: the chatter shows the new name."""
        partner, one = self.record_file()
        action = one.action_pan_rename()
        self.assertEqual(action["res_id"], one.id)
        seller = "base.group_user,dms.group_dms_user,base.group_partner_manager"
        one.with_user(self.user("seller", seller)).name = "final.txt"
        self.assertEqual(one.attachment_id.name, "final.txt")

    def test_moved_out_of_a_record_stays_out(self):
        """C24: the Documents button makes no second file of it."""
        partner, one = self.record_file()
        folder, attachment = one.directory_id, one.attachment_id
        one.directory_id = self.make_folder()
        partner.action_pan_documents()
        self.assertTrue(attachment.exists())
        self.assertFalse(folder.file_ids)
        other = self.company("Other")
        one.directory_id = self.setup._pan_folders_for(other, force=True)
        partner.action_pan_documents()
        other.action_pan_documents()
        self.assertFalse(folder.file_ids)
        self.assertEqual(self.folder_of(other).file_ids, one)
        # What is attached later is a file as ever.
        partner.message_post(body="x", attachments=[("new.txt", b"n")])
        self.assertEqual(folder.file_ids.mapped("name"), ["new.txt"])

    # -- shortcuts ---------------------------------------------------------

    def test_a_shortcut_shows_the_file(self):
        here, there = self.make_folder(), self.make_folder("There")
        one = self.make_file(here)
        two = self.shortcut(one, there)
        self.assertEqual(two.name, "a.txt")
        self.assertEqual(self.text(two), b"one")
        self.assertEqual(two.mimetype, one.mimetype)
        self.assertEqual(two.action_pan_open_original()["res_id"], one.id)
        one.content = b"dHdv"
        self.assertEqual(self.text(two), b"two")
        with self.assertRaises(UserError):
            two.content = b"dHdv"
        self.assertEqual(self.shortcut(two, here).pan_shortcut_id.id, False)
        again = self.File.search(
            [("pan_shortcut_id", "=", one.id), ("directory_id", "=", here.id)]
        )
        self.assertEqual(again.name, "a(1).txt", "It points to the file itself")
        self.assertEqual(two.copy().pan_shortcut_id, one)
        self.assertEqual(there.copy().file_ids.pan_shortcut_id, one)

    def test_a_shortcut_opens_for_who_opens_the_file(self):
        staff, boss = self.staff(), self.boss()
        shut = self.setup._pan_personal_folder(boss, make=True)
        one = self.make_file(shut)
        two = self.shortcut(one.with_user(boss), self.make_folder())
        self.assertTrue(two.with_user(boss).has_access("read"))
        self.assertFalse(two.with_user(staff).has_access("read"))
        self.assertNotIn(two, self.File.with_user(staff).search([]).sudo())
        with self.assertRaises(AccessError):
            self.File.with_user(staff).create(
                {
                    "name": "x",
                    "directory_id": two.directory_id.id,
                    "pan_shortcut_id": one.id,
                }
            )
        plain = self.make_file(self.make_folder("Plain"))
        with self.assertRaises(AccessError):
            plain.with_user(staff).write({"pan_shortcut_id": one.id})

    def test_the_link_of_a_folder_with_a_shortcut(self):
        here, there = self.make_folder(), self.make_folder("There")
        two = self.shortcut(self.make_file(here), there)
        there.access_token = "there"
        self.assertFalse(two.check_access_token("there"), "Not shared itself")

    def test_a_shortcut_in_the_folder_of_a_record(self):
        partner = self.company()
        folder = self.folder_of(partner)
        one = self.make_file(self.make_folder())
        two = self.shortcut(one, folder)
        self.assertFalse(two.attachment_id)
        self.assertEqual(self.text(two), b"one")
        _partner, offer = self.record_file()
        self.assertEqual(
            self.text(self.shortcut(offer, self.make_folder("X"))), b"offer"
        )

    def test_deleting(self):
        here, there = self.make_folder(), self.make_folder("There")
        one = self.make_file(here)
        two = self.shortcut(one, there)
        two.action_pan_trash()
        self.assertFalse(two.exists())
        self.assertTrue(one.active)
        two = self.shortcut(one, there)
        one.action_pan_trash()
        self.assertFalse(two.active)
        one.action_pan_restore()
        self.assertTrue(two.active)
        one.unlink()
        self.assertFalse(two.exists())
