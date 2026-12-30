# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import mute_logger

from .files_common import FilesCase

FAKE = "pan.documents.storage.provider.fake"


class TestTrash(FilesCase):
    def trash(self, model="dms.file", user=None):
        Model = self.env[model].with_user(user or self.env.user)
        return Model.search([("pan_section", "=", "trash")])

    def aged(self, *several, days=31):
        for records in several:
            records.pan_trash_date = fields.Datetime.now() - timedelta(days=days)

    def empty(self):
        """The cron as it runs, in this transaction."""
        self.env.flush_all()
        with self.enter_registry_test_mode():
            self.env.ref("pan_documents.cron_empty_trash").method_direct_trigger()
        self.env.invalidate_all()

    def test_a_file_there_and_back(self):
        folder = self.make_folder()
        one = self.make_file(folder)
        one.action_pan_trash()
        self.assertFalse(self.File.search([("id", "=", one.id)]))
        self.assertIn(one, self.trash())
        self.assertFalse(folder.count_files)
        newer = self.make_file(folder)  # its name is free
        one.action_pan_restore()
        self.assertTrue(one.active)
        self.assertFalse(one.pan_trash_date)
        self.assertEqual((newer.name, one.name), ("a.txt", "a(1).txt"))
        self.assertNotIn(one, self.trash())

    def test_a_folder_takes_everything_along(self):
        folder = self.make_folder()
        below = self.make_folder("Below", folder)
        files = self.make_file(folder) | self.make_file(below, "b.txt")
        archived = self.make_file(below, "old.txt")
        archived.active = False
        earlier = self.make_file(below, "earlier.txt")
        earlier.action_pan_trash()
        folder.action_pan_trash()
        self.assertFalse(self.Directory.search([("id", "in", (folder | below).ids)]))
        self.assertEqual(self.trash("dms.directory"), folder)
        self.assertFalse(any((files | archived).mapped("active")) or below.active)
        twin = self.make_folder()  # its name is free
        folder.action_pan_restore()
        self.assertEqual(folder.name, "Desk(1)")
        self.assertTrue(twin.active and folder.active and below.active)
        self.assertEqual(files.mapped("active"), [True, True])
        self.assertFalse(archived.active, "It was archived before")
        self.assertFalse(archived.pan_trash_date)
        self.assertTrue(earlier.pan_trash_date, "That one was deleted by itself")

    def test_a_file_from_a_trashed_folder_brings_the_folder_back(self):
        folder = self.make_folder()
        below = self.make_folder("Below", folder)
        one, other = self.make_file(below), self.make_file(below, "b.txt")
        folder.action_pan_trash()
        one.action_pan_restore()
        self.assertTrue(folder.active and below.active and one.active)
        self.assertEqual(one.directory_id, below)
        self.assertFalse(other.active)
        self.assertFalse(other.pan_trashed_with_id)
        other.action_pan_restore()
        self.assertTrue(other.active)

    def test_unarchive_restores(self):
        one = self.make_file(self.make_folder())
        one.action_pan_trash()
        one.toggle_active()
        self.assertTrue(one.active)
        self.assertFalse(one.pan_trash_date)

    def test_nothing_goes_into_a_trashed_folder(self):
        folder, other = self.make_folder(), self.make_folder("Other")
        one = self.make_file(other)
        folder.action_pan_trash()
        with self.assertRaises(ValidationError):
            one.directory_id = folder
        with self.assertRaises(ValidationError):
            self.make_file(folder, "new.txt")
        with self.assertRaises(ValidationError):
            other.parent_id = folder

    def test_who_may(self):
        staff, boss = self.staff(), self.boss()
        folder = self.make_folder()
        theirs = self.make_file(folder)
        own = self.make_file(folder.with_user(staff), "own.txt")
        self.assertFalse(theirs.with_user(staff).pan_can_trash)
        self.assertTrue(own.with_user(staff).pan_can_trash)
        with self.assertRaises(AccessError):
            theirs.with_user(staff).action_pan_trash()
        with self.assertRaises(AccessError):
            folder.with_user(staff).action_pan_trash()
        own.with_user(staff).action_pan_trash()
        with self.assertRaises(AccessError):
            own.with_user(staff).unlink()
        with self.assertRaises(AccessError):
            theirs.with_user(staff).write({"pan_trash_date": fields.Datetime.now()})
        with self.assertRaises(AccessError):
            folder.with_user(staff).write({"active": False})
        folder.with_user(boss).action_pan_trash()
        self.assertTrue(folder.pan_trash_date)

    def test_a_locked_file_stays(self):
        boss, other = self.boss(), self.boss("other")
        folder = self.make_folder()
        one = self.make_file(folder)
        one.with_user(other).lock()
        with self.assertRaises(AccessError):
            one.with_user(boss).action_pan_trash()
        with self.assertRaises(AccessError):
            folder.with_user(boss).action_pan_trash()
        self.assertTrue(one.active and folder.active)

    def test_a_hidden_file_keeps_its_folder(self):
        boss = self.boss()
        folder = self.make_folder()
        group = self.env["dms.access.group"].create({"name": "Pay"})
        group.explicit_user_ids = False
        self.make_file(folder, pan_access_group_ids=group.ids)
        with self.assertRaises(UserError):
            folder.with_user(boss).action_pan_trash()

    def test_links_close_and_open_again(self):
        folder = self.make_folder()
        below = self.make_folder("Below", folder)
        one = self.make_file(below)
        folder.access_token, one.access_token = "folder", "file"
        self.assertTrue(one.check_access_token("file"))
        self.assertTrue(one.check_access_token("folder"))
        folder.action_pan_trash()
        self.assertFalse(one.check_access_token("file"))
        self.assertFalse(one.check_access_token("folder"))
        self.assertFalse(folder.check_access_token("folder"))
        self.assertFalse(below.check_access_token("folder"))
        folder.action_pan_restore()
        self.assertTrue(one.check_access_token("file"))
        self.assertTrue(below.check_access_token("folder"))

    def test_no_mail_into_the_trash(self):
        folder = self.make_folder()
        folder.write({"alias_name": "scans", "alias_process": "files"})
        folder.action_pan_trash()
        error = self.Directory._alias_get_error(None, {}, folder.alias_id)
        self.assertTrue(error)
        self.assertTrue(folder._pan_mail_refused({}))
        folder.action_pan_restore()
        self.assertFalse(folder.pan_trash_date)

    def test_the_file_of_a_record(self):
        partner, one = self.record_file()
        attachment = one.attachment_id
        one.action_pan_trash()
        self.assertTrue(attachment.exists(), "The chatter keeps it")
        self.assertEqual(attachment.res_id, partner.id)
        partner.action_pan_documents()  # and makes no second file of it
        files = self.File.with_context(active_test=False)
        files = files.search([("directory_id", "=", one.directory_id.id)])
        self.assertEqual(files, one)
        one.action_pan_restore()
        self.assertEqual(one.attachment_id, attachment)
        with self.assertRaises(UserError):
            one.directory_id.action_pan_trash()
        with self.assertRaises(UserError):
            self.folder("customers").action_pan_trash()
        one.action_pan_trash()
        one.unlink()
        self.assertFalse(attachment.exists())

    def test_the_cron(self):
        folder = self.make_folder()
        inside = self.make_file(folder)
        other = self.make_folder("Other")
        old, new = self.make_file(other), self.make_file(other, "new.txt")
        archived = self.make_file(other, "archived.txt")
        archived.active = False
        (old | new).action_pan_trash()
        folder.action_pan_trash()
        self.aged(old | inside, folder)
        self.empty()
        self.assertFalse((old | inside).exists())
        self.assertFalse(folder.exists())
        self.assertTrue(new.exists())
        self.assertTrue(archived.exists(), "Archived is not deleted")

    def test_the_cron_never_or_later(self):
        params = self.env["ir.config_parameter"]
        one = self.make_file(self.make_folder())
        one.action_pan_trash()
        self.aged(one)
        for days in ("0", "60"):
            params.set_param("pan_documents.trash_days", days)
            self.empty()
            self.assertTrue(one.exists())
        params.set_param("pan_documents.trash_days", "soon")
        with self.assertLogs("odoo.addons.pan_documents.models.files_settings"):
            self.empty()
        self.assertFalse(one.exists())

    def test_zero_is_a_setting(self):
        self.env["res.config.settings"].create(
            {"pan_documents_trash_days": 0, "pan_documents_versions": 0}
        ).execute()
        values = self.env["res.config.settings"].create({})
        self.assertEqual(values.pan_documents_trash_days, 0)
        self.assertEqual(values.pan_documents_versions, 0)

    @mute_logger("odoo.addons.pan_documents.models.files_trash")
    def test_one_that_cannot_go_does_not_stop_the_others(self):
        folder = self.make_folder()
        bad, good = self.make_file(folder, "bad.txt"), self.make_file(folder)
        (bad | good).action_pan_trash()
        self.aged(bad | good)
        unlink = type(self.File).unlink

        def refuse(files):
            if bad in files:
                raise UserError("no")
            return unlink(files)

        self.patch(type(self.File), "unlink", refuse)
        self.empty()
        self.assertTrue(bad.exists())
        self.assertFalse(good.exists())

    def test_added_at_the_same_moment(self):
        """A file that was being added while its folder went into the trash."""
        folder = self.make_folder()
        one = self.make_file(folder)
        folder.action_pan_trash()
        self.aged(folder)
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE dms_file SET active = true, pan_trash_date = NULL WHERE id = %s",
            [one.id],
        )
        self.env.invalidate_all()
        self.empty()
        self.assertTrue(one.exists() and folder.exists())
        self.assertTrue(folder.active)

    def test_the_drive_forgets_and_gets_it_again(self):
        fake = self.env[FAKE]
        fake._fake_reset()
        self.addCleanup(fake._fake_reset)
        self.env["dms.storage"].search(
            [("pan_role", "!=", False)]
        ).pan_provider_model = FAKE
        folder = self.make_folder()
        one = self.make_file(folder)
        folder.action_pan_trash()
        self.assertFalse(fake._list(folder))
        self.assertFalse(one.pan_remote_ref)
        one.action_pan_restore()
        self.assertEqual(
            [c[0] for c in fake._fake_calls()], ["upload", "delete", "upload"]
        )
        self.assertTrue(one.pan_remote_ref)
        one.action_pan_trash()
        one.unlink()
        self.assertEqual([c[0] for c in fake._fake_calls()].count("delete"), 2)

    def test_a_copy_of_a_trashed_file_is_no_trash(self):
        one = self.make_file(self.make_folder())
        one.action_pan_trash()
        copy = one.copy()
        self.assertTrue(copy.active)
        self.assertFalse(copy.pan_trash_date)

    def test_size_of_a_trashed_folder(self):
        folder = self.make_folder()
        self.make_file(folder, content=b"12345")
        folder.action_pan_trash()
        self.assertEqual(folder.size, 5)
