# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The trash, shortcuts and versions with what the apps do with files."""

import base64

from odoo.exceptions import UserError, ValidationError
from odoo.tests import HttpCase, tagged

from ..models.pan_documents_zip import MAX_MB
from .files_common import FilesCase
from .test_apps import AppsCase
from .test_pdf import pdf


class TestFilesWithApps(FilesCase):
    def shortcut(self, dms_file, folder):
        return dms_file._pan_make_shortcuts(folder)

    def color_action(self, folder):
        action = self.env["ir.actions.server"].create(
            {
                "name": "Color",
                "model_id": self.env["ir.model"]._get_id("dms.file"),
                "state": "code",
                "code": "records.write({'color': 3})",
            }
        )
        line = self.env["pan.documents.action"].search([("action_id", "=", action.id)])
        folder.pan_action_ids = line
        return line

    def test_nothing_is_done_with_the_trash(self):
        folder = self.make_folder()
        line = self.color_action(folder)
        one = self.make_file(folder)
        self.assertTrue(self.File.pan_file_actions(one.ids)["actions"])
        one.action_pan_trash()
        self.assertEqual(
            self.File.pan_file_actions(one.ids),
            {"actions": [], "pdf": False, "trash": True},
        )
        partner = self.company()
        for what in (
            lambda: one.pan_run_action(line.id),
            lambda: self.File.pan_zip_check(one.ids),
            lambda: one.pan_attach("res.partner", partner.id),
            lambda: one.pan_links(),
            lambda: one._pan_make("res.partner", one, lambda f: {"name": f.name}),
        ):
            with self.assertRaisesRegex(UserError, "in the trash"):
                what()

    def test_no_zip_of_a_folder_in_the_trash(self):
        folder = self.make_folder()
        self.make_file(folder)
        below = self.make_folder("Below", folder)
        self.make_file(below, "b.txt")
        below.action_pan_trash()
        paths = [path for path, _f in self.File._pan_zip_entries(folder)]
        self.assertEqual(paths, ["a.txt"])
        with self.assertRaisesRegex(UserError, "in the trash"):
            below.action_pan_download_zip()

    def test_add_to_a_folder_in_the_trash(self):
        folder = self.make_folder()
        folder.action_pan_trash()
        attachment = self.env["ir.attachment"].create({"name": "a.txt", "raw": b"a"})
        wizard = self.env["pan.documents.add"].create(
            {"attachment_ids": attachment.ids, "directory_id": folder.id}
        )
        with self.assertRaises(ValidationError):
            wizard.action_add()

    def test_an_action_on_a_shortcut(self):
        here, there = self.make_folder("Here"), self.make_folder("There")
        line = self.color_action(there)
        one = self.make_file(here)
        two = self.shortcut(one, there)
        two.pan_run_action(line.id)
        self.assertEqual((one.color, two.color), (3, 0))

    def test_zip_of_a_shortcut(self):
        one = self.make_file(self.make_folder("Here"), content=b"x" * 1024 * 1024 * 2)
        two = self.shortcut(one, self.make_folder("There"))
        [(path, dms_file)] = two._pan_zip_entries()
        self.assertEqual(path, "a.txt")
        self.assertEqual(len(dms_file._pan_zip_content()), 1024 * 1024 * 2)
        self.env["ir.config_parameter"].set_param(MAX_MB, "1")
        with self.assertRaisesRegex(UserError, "at most"):
            two._pan_zip_entries()

    def test_pages_of_a_shortcut(self):
        """The new file is next to the file, for the same people."""
        board = self.env["dms.access.group"].create({"name": "Board"})
        one = self.make_file(
            self.make_folder("Here"),
            "a.pdf",
            pdf(100, 110),
            pan_access_group_ids=board.ids,
        )
        two = self.shortcut(one, self.make_folder("There"))
        [info] = two.pan_pdf_info()
        self.assertEqual(info["id"], one.id)
        plan = [{"name": "p", "pages": [[one.id, 0, 0]]}]
        made = self.File.browse(two.pan_pdf_make(plan, "trash"))
        self.assertEqual(made.directory_id, one.directory_id)
        self.assertEqual(made.pan_access_group_ids, board)
        self.assertTrue(one.pan_trash_date)

    def test_pages_need_the_right_to_delete(self):
        one = self.make_file(self.make_folder(), "a.pdf", pdf(100))
        plan = [{"name": "p", "pages": [[one.id, 0, 0]]}]
        with self.assertRaisesRegex(UserError, "right to delete"):
            one.with_user(self.staff()).pan_pdf_make(plan, "trash")
        self.assertEqual(one.directory_id.file_ids, one)


class TestTrashOfApps(AppsCase):
    def setUp(self):
        super().setUp()
        self.require("purchase.order", "Purchase")
        self.app("purchase.order")
        self.order = self.env["purchase.order"].create(
            {"partner_id": self.company("Vendor").id}
        )
        self.attachment = self.attach(self.order)
        self.dms_file = self.file_of(self.attachment)

    def files(self):
        found = self.File.with_context(active_test=False)
        return found.search([("directory_id", "=", self.folder_of(self.order).id)])

    def test_filed_once(self):
        """In the trash, the button does not make a second file of it."""
        self.dms_file.action_pan_trash()
        self.order.action_pan_documents()
        self.App.search([("model", "=", "purchase.order")])._pan_bring_batch()
        self.assertEqual(self.files(), self.dms_file)
        self.assertTrue(self.dms_file.pan_trash_date)
        self.assertTrue(self.attachment.exists())
        self.dms_file.action_pan_restore()
        self.assertTrue(self.dms_file.active)

    def test_moved_out_stays_out(self):
        purchases = self.folder("purchases")
        self.dms_file.directory_id = purchases
        self.order.action_pan_documents()
        self.assertFalse(self.files())
        self.assertTrue(self.attachment.exists())
        other = self.order.copy()
        self.attachment.res_id = other.id
        self.assertTrue(self.file_of(self.attachment))

    def test_the_folder_stays(self):
        with self.assertRaises(UserError):
            self.folder_of(self.order).action_pan_trash()
        with self.assertRaises(UserError):
            self.app("purchase.order").directory_id.action_pan_trash()

    def test_new_version_of_the_file_of_a_record(self):
        self.dms_file.content = base64.b64encode(b"new")
        self.assertEqual(self.attachment.raw, b"new")
        self.assertEqual(
            self.dms_file.pan_version_ids.mapped("checksum"),
            [self.attachment._compute_checksum(b"content")],
        )


@tagged("post_install", "-at_install")
class TestTrashShared(HttpCase, FilesCase):
    def test_zip_of_a_shared_folder(self):
        folder = self.make_folder()
        self.make_file(folder, "stays.txt")
        self.make_file(folder, "gone.txt").action_pan_trash()
        folder._portal_ensure_token()
        url = f"/my/dms/directory/{folder.id}/zip?access_token={folder.access_token}"
        response = self.url_open(url)
        self.assertEqual(response.headers["Content-Type"], "application/zip")
        self.assertIn(b"stays.txt", response.content)
        self.assertNotIn(b"gone.txt", response.content)
        folder.action_pan_trash()
        response = self.url_open(url, allow_redirects=False)
        self.assertNotEqual(response.headers["Content-Type"], "application/zip")
