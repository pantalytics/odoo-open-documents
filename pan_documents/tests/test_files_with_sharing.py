# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The trash, shortcuts and versions of what is shared."""

import base64
import io
import zipfile
from datetime import timedelta

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .test_link_upload import LinkUploadCase

SHARED = [("pan_section", "=", "shared")]
TRASH = [("pan_section", "=", "trash")]


def b64(content):
    return base64.b64encode(content)


class SharedFilesCase(LinkUploadCase):
    def key_of(self, target, partner=None):
        """The key of the personal link of someone without a login."""
        self.share(target, partner or self.guest)
        rows = self.env["pan.documents.access"].sudo()
        return rows.search([], order="id desc", limit=1).access_token

    def get(self, path, key=None):
        self.env.flush_all()
        url = path + (f"?access_token={key}" if key else "")
        return self.url_open(url, allow_redirects=False)

    def download(self, dms_file, key=None):
        """What comes back, or None when it is not opened."""
        got = self.get(f"/my/dms/file/{dms_file.id}/download", key)
        return got.content if got.status_code == 200 else None

    def zip_names(self, folder, key=None):
        got = self.get(f"/my/dms/directory/{folder.id}/zip", key)
        if got.headers.get("Content-Type") != "application/zip":
            return None
        with zipfile.ZipFile(io.BytesIO(got.content)) as archive:
            return sorted(archive.namelist())

    def ask(self, folder):
        one = self.env["pan.documents.request"].with_user(self.editor)
        one = one.create(
            {
                "name": "Contract",
                "partner_id": self.guest.id,
                "directory_id": folder.id,
            }
        )
        one.action_send()
        return one

    def finds(self, user, model, domain):
        self.env.flush_all()
        self.env.invalidate_all()
        return self.env[model].with_user(user).search(domain).sudo()


@tagged("post_install", "-at_install")
class TestTrashShared(SharedFilesCase):
    def test_no_link_opens_the_trash(self):
        below = self.files[self.sub]
        folder_key = self.general(self.top, link=True)
        file_key = self.general(below, link=True)
        mine = self.key_of(self.top)
        mine_file = self.key_of(below)
        keys = (folder_key, file_key, mine, mine_file)

        def opened():
            files = [self.download(below, key) is not None for key in keys]
            pages = [
                self.get(self.path(self.sub), key).status_code == 200
                for key in (folder_key, mine)
            ]
            zips = [
                self.zip_names(folder, key) is not None
                for folder in (self.top, self.sub)
                for key in (folder_key, mine)
            ]
            return files, pages, zips

        everything = ([True] * 4, [True] * 2, [True] * 4)
        self.assertEqual(opened(), everything)
        below.action_pan_trash()
        self.assertEqual(opened()[0], [False] * 4)
        self.assertNotIn("Sub/Sub.txt", self.zip_names(self.top, mine))
        below.action_pan_restore()
        self.assertEqual(opened(), everything)
        self.top.action_pan_trash()
        self.assertEqual(opened(), ([False] * 4, [False] * 2, [False] * 4))
        self.top.action_pan_restore()
        self.assertEqual(opened(), everything)

    def test_shared_with_a_person(self):
        below = self.files[self.sub]
        self.share(self.top, self.other, "edit")
        self.share(below, self.portal)
        everything = {"active_test": False}
        for user, target in (
            (self.other, self.top),
            (self.other, below),
            (self.portal, below),
        ):
            self.assertTrue(target.with_user(user).has_access("read"))
        self.top.action_pan_trash()
        for user in (self.other, self.portal):
            for target in (self.top, self.sub, below):
                one = target.with_user(user).with_context(**everything)
                self.assertFalse(one.has_access("read"), (user.login, target))
                self.assertNotIn(target, self.finds(user, target._name, TRASH))
                self.assertNotIn(target, self.finds(user, target._name, SHARED))
        self.assertIn(self.top, self.finds(self.viewer, "dms.directory", TRASH))
        self.top.action_pan_restore()
        self.assertTrue(self.top.with_user(self.other).has_access("write"))
        self.assertTrue(below.with_user(self.portal).has_access("read"))

    def test_the_portal_page_of_a_colleague(self):
        """Who may read the trash finds it in the trash, not in the portal."""
        self.assertTrue(self.top.with_user(self.viewer).has_access("read"))
        self.top.action_pan_trash()
        self.viewer.password = "sh_viewer"
        self.authenticate("sh_viewer", "sh_viewer")
        self.assertNotEqual(self.get(self.path(self.top)).status_code, 200)
        self.assertIsNone(self.download(self.file))
        self.assertIsNone(self.zip_names(self.top))
        self.send(self.top, [("late.txt", b"n")])
        files = self.File.with_context(active_test=False)
        self.assertEqual(files.search_count([("directory_id", "=", self.top.id)]), 1)

    def test_the_trash_shows_nobody_more(self):
        """Not what is only for some, and not to who had it by a share."""
        secret = self.files[self.secret]
        self.file.pan_access_group_ids = self.few
        (self.file | secret).action_pan_trash()
        for user in (self.viewer, self.other, self.plain, self.portal):
            found = self.finds(user, "dms.file", TRASH) if user != self.plain else None
            self.assertFalse(found and found & (self.file | secret), user.login)
        self.assertIn(self.file, self.finds(self.editor, "dms.file", TRASH))

    def test_an_editor_by_a_share_puts_nothing_in_the_trash(self):
        self.share(self.top, self.other, "edit")
        mine = self.File.with_user(self.other).create(
            {"name": "mine.txt", "directory_id": self.top.id, "content": b64(b"x")}
        )
        self.assertFalse(mine.pan_can_trash)
        with self.assertRaises(AccessError):
            mine.action_pan_trash()
        self.assertTrue(mine.sudo().active)

    def test_no_new_shares_in_the_trash(self):
        self.file.action_pan_trash()
        target = self.file.with_user(self.editor)
        self.assertFalse(target.pan_may_share)
        with self.assertRaises(UserError):
            self.share(self.file, self.other)
        with self.assertRaises(UserError):
            target.get_portal_url()
        self.assertFalse(self.file.access_token)

    def test_closed_while_in_the_trash(self):
        """A share does not outlive that its folder closed for someone."""
        below = self.files[self.sub]
        self.share(self.sub, self.other)
        self.share(below, self.other)
        self.sub.action_pan_trash()
        self.top.group_ids = self.edits
        self.sub.action_pan_restore()
        self.assertFalse(self.sub.pan_access_ids)
        self.assertFalse(below.pan_access_ids)

    def test_the_place_of_a_request(self):
        for target in ("place", "folder"):
            one = self.ask(self.sub)
            place = one.file_id
            url = one._pan_url().partition(one.get_base_url())[2]
            self.assertIn('name="ufile"', self.get(url).text)
            trashed = place if target == "place" else self.sub
            trashed.action_pan_trash()
            self.assertNotIn('name="ufile"', self.get(url).text)
            self.assertTrue(one._pan_receive("scan.pdf", b"%PDF-1.4 x"))
            self.assertFalse(place.active)
            with self.assertRaises(UserError):
                one.action_remind()
            trashed.action_pan_restore()
            self.assertIn('name="ufile"', self.get(url).text)
            self.assertFalse(one._pan_receive("scan.pdf", b"%PDF-1.4 x"))
            self.assertEqual((one.state, one.file_id), ("received", place))
            self.assertEqual(place.directory_id, self.sub)

    def test_a_place_that_is_emptied_away(self):
        """Its request ends: the file would come back in a folder nobody chose."""
        one, two = self.ask(self.top), self.ask(self.sub)
        one.file_id.action_pan_trash()
        self.sub.action_pan_trash()
        with freeze_time(fields.Datetime.now() + timedelta(days=40)):
            self.env.flush_all()
            with self.enter_registry_test_mode():
                self.env.ref("pan_documents.cron_empty_trash").method_direct_trigger()
        self.env.invalidate_all()
        self.assertFalse(self.sub.exists())
        self.assertEqual((one | two).mapped("state"), ["cancelled", "cancelled"])
        self.assertFalse((one | two).file_id)

    def test_no_request_into_the_trash(self):
        self.sub.action_pan_trash()
        with self.assertRaises(UserError):
            self.ask(self.sub)


@tagged("post_install", "-at_install")
class TestShortcutsShared(SharedFilesCase):
    def shortcut(self, original, folder):
        return original._pan_make_shortcuts(folder)

    def test_neither_file_nor_name(self):
        """A shortcut in a shared folder does not open what it points to."""
        secret = self.files[self.secret]
        one = self.shortcut(secret, self.sub)
        one.name = "hidden-name.txt"
        self.share(self.sub, self.other)
        # Nobody can share the shortcut itself; and a row there opens nothing.
        self.env["pan.documents.access"].sudo().create(
            {"file_id": one.id, "partner_id": self.portal.partner_id.id}
        )
        self.sub.pan_internal_access = "view"
        link = self.general(self.sub, link=True)
        mine = self.key_of(self.sub)
        for user in (self.other, self.viewer, self.portal, self.plain):
            asked = one.with_user(user)
            self.assertFalse(asked.has_access("read"), user.login)
            with self.assertRaises(AccessError):
                asked.read(["name"])
        for user in (self.other, self.viewer):
            found = self.finds(user, "dms.file", [("directory_id", "=", self.sub.id)])
            self.assertEqual(found, self.files[self.sub])
            self.assertFalse(secret.with_user(user).has_access("read"))
        for key in (link, mine):
            self.assertNotIn("hidden-name", self.get(self.path(self.sub), key).text)
            self.assertEqual(self.zip_names(self.sub, key), ["Sub.txt"])
            self.assertIsNone(self.download(one, key))
            self.assertIsNone(self.download(secret, key))

    def test_to_a_file_one_may_read(self):
        """Inside the shared folder both open, by the same link."""
        one = self.shortcut(self.files[self.sub], self.top)
        one.name = "short.txt"
        key = self.key_of(self.top)
        self.assertEqual(self.download(one, key), b"plan")
        self.assertIn("short.txt", self.zip_names(self.top, key))

    def test_share_the_file_it_points_to(self):
        one = self.shortcut(self.file, self.sub).with_user(self.editor)
        self.assertTrue(one.pan_may_share)
        context = one.action_pan_share()["context"]
        self.assertEqual(context["active_id"], self.file.id)
        with self.assertRaises(UserError):
            self.share(one, self.other)
        one.get_portal_url()
        self.assertFalse(one.sudo().access_token)
        self.assertTrue(self.file.access_token)


@tagged("post_install", "-at_install")
class TestVersionsShared(SharedFilesCase):
    def version_of(self, dms_file, content=b"two"):
        dms_file.content = b64(content)
        return dms_file.pan_version_ids[:1]

    def test_for_who_reads_the_file_now(self):
        version = self.version_of(self.file)
        row = self.share(self.file, self.other)
        url = f"/web/content/pan.documents.version/{version.id}/content"
        self.assertEqual(self.finds(self.other, version._name, []), version)
        with self.assertRaises(AccessError):
            version.with_user(self.other).action_pan_restore()
        row.sudo().unlink()
        self.assertFalse(self.finds(self.other, version._name, []))
        key = self.general(self.file, link=True)
        mine = self.key_of(self.file)
        stored = self.env["ir.attachment"].search(
            [("res_model", "=", version._name), ("res_id", "=", version.id)]
            + [("res_field", "=", "content")]
        )
        self.assertTrue(stored)
        self.assertFalse(stored.access_token)
        for one_key in (None, key, mine):
            self.assertEqual(self.download(self.file, one_key), one_key and b"two")
            for path in (url, f"/web/content/{stored.id}"):
                got = self.get(path, one_key)
                self.assertNotIn(b"plan", got.content)
                self.assertNotEqual(got.status_code, 200)

    def test_what_comes_in_replaces_nothing(self):
        """Not the file, not a version, also when it has the same name."""
        version = self.version_of(self.file)
        key = self.general(self.top, link=True, upload=True)
        self.send(self.top, [("Team.txt", b"from outside")], key)
        self.assertEqual(self.names(self.top), ["Team(1).txt", "Team.txt"])
        self.assertEqual(self.file.with_context(bin_size=False).content, b64(b"two"))
        self.assertEqual(self.file.pan_version_ids, version)
        one = self.ask(self.top)
        place = one.file_id
        place.with_context(pan_request_receives=True).content = b64(b"of a colleague")
        self.assertFalse(one._pan_receive("scan.pdf", b"%PDF-1.4 x"))
        self.assertNotEqual(one.file_id, place)
        self.assertEqual(
            place.with_context(bin_size=False).content, b64(b"of a colleague")
        )
        self.assertFalse(place.pan_version_ids)

    def test_a_locked_file(self):
        self.file.locked_by = self.editor
        self.share(self.file, self.other, "edit")
        with self.assertRaises(UserError):
            self.file.with_user(self.other).write({"content": b64(b"other")})
            self.env.flush_all()
        key = self.general(self.top, link=True, upload=True)
        self.send(self.top, [("Team.txt", b"from outside")], key)
        self.assertEqual(self.file.with_context(bin_size=False).content, b64(b"plan"))
        one = self.ask(self.top)
        place = one.file_id
        place.locked_by = self.editor
        self.assertFalse(one._pan_receive("scan.pdf", b"%PDF-1.4 x"))
        self.assertNotEqual(one.file_id, place)
        self.assertFalse(place.content)


@tagged("post_install", "-at_install")
class TestLinkForWhoMayShare(SharedFilesCase):
    def test_portal_url(self):
        """Any reader could make a public link with it, or read the one there is."""
        for target in (self.top, self.file):
            for made in (False, True):
                asked = target.with_user(self.viewer)
                self.assertTrue(asked.has_access("read"))
                self.assertFalse(asked.pan_may_share)
                with self.assertRaises(AccessError):
                    asked.get_portal_url()
                self.assertNotIn("access_token", asked._get_share_url())
                self.assertNotIn("access_token", asked._get_share_url(redirect=True))
                self.assertEqual(bool(target.access_token), made)
                url = target.with_user(self.editor).get_portal_url()
                self.assertIn(target.access_token, url)
            key = target.access_token
            self.assertTrue(target.with_user(self.public).check_access_token(key))
