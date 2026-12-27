# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError

from .files_common import FilesCase


class TestSections(FilesCase):
    def section(self, name, user, model="dms.file", **options):
        Model = self.env[model].with_user(user)
        return Model.search([("pan_section", "=", name)], **options).sudo()

    def test_my_drive(self):
        staff, boss = self.staff(), self.boss()
        self.assertFalse(self.section("mine", staff))
        Mine = self.Directory.with_user(staff)
        folder = Mine.browse(Mine.pan_my_drive())
        self.assertEqual(Mine.pan_my_drive(), folder.id, "Made once")
        one = self.make_file(folder)
        self.assertEqual(self.section("mine", staff), one.sudo())
        self.assertEqual(self.section("mine", staff, "dms.directory"), folder.sudo())
        self.assertFalse(self.section("mine", boss))
        self.assertFalse(folder.with_user(boss).has_access("read"))
        self.assertFalse(one.with_user(boss).has_access("read"))
        self.assertFalse(one.pan_company_id)
        below = Mine.create({"name": "Below", "parent_id": folder.id})
        self.assertFalse(below.pan_company_id)
        with self.assertRaises(AccessError):
            folder.write({"pan_personal_user_id": boss.id})
        one.unlink()  # one's own

    def test_my_drive_is_for_internal_users(self):
        portal = self.user("portal-docs", "base.group_portal")
        with self.assertRaises(AccessError):
            self.Directory.with_user(portal).pan_my_drive()

    def test_not_taken_from_the_others(self):
        staff = self.staff()
        Mine = self.Directory.with_user(staff)
        mine = Mine.browse(Mine.pan_my_drive())
        folder = self.make_folder()
        theirs = self.make_file(folder)
        own = self.make_file(folder.with_user(staff), "own.txt")
        with self.assertRaises(AccessError):
            theirs.with_user(staff).directory_id = mine
        with self.assertRaises(AccessError):
            folder.with_user(staff).parent_id = mine
        own.directory_id = mine
        self.assertEqual(own.directory_id, mine)

    def test_star(self):
        staff, boss = self.staff(), self.boss()
        one = self.make_file(self.make_folder())
        one.with_user(boss).lock()
        self.env.flush_all()
        date = one.write_date
        mine = one.with_user(staff)
        mine.pan_starred = True
        mine.write({"pan_starred": True})
        self.assertTrue(mine.pan_starred)
        self.assertFalse(one.with_user(boss).pan_starred)
        self.assertEqual(self.section("starred", staff), one)
        self.assertFalse(self.section("starred", boss))
        self.assertEqual((one.write_date, one.write_uid), (date, boss))
        mine.pan_starred = False
        self.assertFalse(self.section("starred", staff))
        folder = self.make_folder("Star").with_user(staff)
        folder.starred = True
        self.assertEqual(self.section("starred", staff, "dms.directory"), folder.sudo())

    def test_no_star_on_what_one_cannot_open(self):
        staff = self.staff()
        mine = self.setup._pan_personal_folder(self.boss(), make=True)
        one = self.make_file(mine)
        with self.assertRaises(AccessError):
            one.with_user(staff).write({"pan_starred": True})
        with self.assertRaises(AccessError):
            one.with_user(staff).pan_opened()

    def test_recent(self):
        staff = self.staff()
        folder = self.make_folder()
        first, last, never = (self.make_file(folder, f"{n}.txt") for n in "bac")
        self.assertFalse(self.section("recent", staff))
        for one, minutes in ((first, 9), (last, 5)):
            one.with_user(staff).pan_opened()
            one.with_user(staff).pan_opened()
            self.env["pan.documents.opened"].search([("file_id", "=", one.id)]).date = (
                fields.Datetime.now() - timedelta(minutes=minutes)
            )
        self.env.flush_all()
        self.assertEqual(
            self.section("recent", staff, order="name asc").ids, [last.id, first.id]
        )
        self.assertNotIn(never, self.section("recent", staff))
        opened = self.env["pan.documents.opened"].search([("file_id", "=", last.id)])
        opened.date = fields.Datetime.now() - timedelta(days=31)
        self.assertEqual(self.section("recent", staff), first)
        self.env["pan.documents.opened"]._gc_opened()
        self.assertFalse(opened.exists())
        File = self.File.with_user(staff)
        groups = File.formatted_read_group(
            [("pan_section", "=", "recent")], ["directory_id"], ["__count"]
        )
        self.assertEqual(groups[0]["__count"], 1)

    def test_shared_with_me(self):
        staff, boss = self.staff(), self.boss()
        group = self.env["dms.access.group"].create(
            {"name": "Two", "perm_create": True}
        )
        group.explicit_user_ids = staff | boss
        folder = self.make_folder()
        one = self.make_file(
            folder.with_user(boss), pan_access_group_ids=group.ids
        ).sudo()
        self.make_file(folder, "plain.txt")
        self.assertEqual(self.section("shared", staff), one)
        self.assertFalse(self.section("shared", boss), "Their own")

    def test_the_folder_tree_next_to_a_section(self):
        category = [("pan_section", "=", "trash")]
        self.assertEqual(
            self.File._search_panel_directory(category_domain=category), (None, None)
        )
        category.append(("directory_id", "=", 3))
        self.assertEqual(
            self.File._search_panel_directory(category_domain=category), ("=", 3)
        )
        names = self.File.search_panel_select_range(
            "pan_section", enable_counters=False, expand=True
        )["values"]
        self.assertEqual(
            [one["id"] for one in names],
            ["mine", "shared", "recent", "starred", "trash"],
        )
