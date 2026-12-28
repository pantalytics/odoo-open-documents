# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import json

from odoo.exceptions import AccessError
from odoo.http import Request
from odoo.tests import HttpCase, tagged

from .files_common import FilesCase


class TestVersions(FilesCase):
    def put(self, dms_file, content):
        dms_file.write({"content": base64.b64encode(content)})

    def test_keep_restore_delete(self):
        one = self.make_file(self.make_folder())
        self.assertFalse(one.pan_version_ids)
        self.put(one, b"one")
        self.assertFalse(one.pan_version_ids, "Nothing changed")
        self.put(one, b"two")
        self.put(one, b"three")
        self.assertEqual([self.text(v) for v in one.pan_version_ids], [b"two", b"one"])
        self.assertEqual(one.pan_version_count, 2)
        one.pan_version_ids[1].action_pan_restore()
        self.assertEqual(self.text(one), b"one")
        self.assertEqual(
            [self.text(v) for v in one.pan_version_ids], [b"three", b"two"]
        )
        one.pan_version_ids[0].action_pan_delete()
        self.assertEqual([self.text(v) for v in one.pan_version_ids], [b"two"])

    def pointer(self, folder="Pointers"):
        bill = self.env["res.partner"].create({"name": "Has a file"})
        attachment = self.env["ir.attachment"].create(
            {
                "name": "a.txt",
                "raw": b"orig",
                "res_model": bill._name,
                "res_id": bill.id,
            }
        )
        one = self.env["dms.file"].create(
            {
                "name": "a.txt",
                "directory_id": self.make_folder(folder).id,
                "attachment_id": attachment.id,
            }
        )
        return one, attachment

    def test_a_file_made_of_an_attachment(self):
        """2026-12-27: its versions had the attachment, not what people wrote since."""
        one, _attachment = self.pointer()
        self.put(one, b"mine")
        self.put(one, b"theirs")
        self.assertEqual(
            [self.text(v) for v in one.pan_version_ids], [b"mine", b"orig"]
        )
        one.pan_version_ids[1].action_pan_restore()
        self.assertEqual(self.text(one), b"orig")
        self.assertEqual(
            [self.text(v) for v in one.pan_version_ids], [b"theirs", b"mine"]
        )

    def test_the_attachment_it_was_made_of_goes(self):
        one, attachment = self.pointer()
        same, other = self.pointer("Others")
        self.put(one, b"mine")
        (attachment | other).unlink()
        self.assertFalse(same.exists())
        self.assertEqual(self.text(one), b"mine")
        self.assertFalse(one.attachment_id)

    def test_a_restore_keeps_what_was_there(self):
        """Also when the versions were switched off since."""
        one = self.make_file(self.make_folder())
        self.put(one, b"two")
        self.env["ir.config_parameter"].set_param("pan_documents.versions", "0")
        one.pan_version_ids.action_pan_restore()
        self.assertEqual(self.text(one), b"one")
        self.assertIn(b"two", [self.text(v) for v in one.pan_version_ids])

    def test_a_rename_is_no_version(self):
        one = self.make_file(self.make_folder())
        one.name = "b.txt"
        self.assertFalse(one.pan_version_ids)

    def test_the_oldest_go(self):
        self.env["ir.config_parameter"].set_param("pan_documents.versions", "2")
        one = self.make_file(self.make_folder(), content=b"0")
        for number in b"1", b"2", b"3":
            self.put(one, number)
        self.assertEqual([self.text(v) for v in one.pan_version_ids], [b"2", b"1"])
        self.env["ir.config_parameter"].set_param("pan_documents.versions", "0")
        self.put(one, b"4")
        self.assertEqual([self.text(v) for v in one.pan_version_ids], [b"2", b"1"])

    def test_the_new_content_is_there_when_the_oldest_goes(self):
        self.env["ir.config_parameter"].set_param("pan_documents.versions", "1")
        folder = self.make_folder()
        files = self.make_file(folder, content=b"0") | self.make_file(folder, "b.txt")
        for number in b"1", b"2", b"3", b"4":
            self.put(files, number)
            self.env.flush_all()
            self.env.invalidate_all()
            for one in files:
                self.assertEqual(self.text(one), number)
                self.assertEqual(one.pan_version_count, 1)
        partner, one = self.record_file()
        for number in b"1", b"2", b"3":
            self.put(one, number)
            self.env.flush_all()
            self.env.invalidate_all()
            self.assertEqual(self.text(one), number)
            self.assertEqual(one.attachment_id.raw, number)

    def test_nobody_pushes_out_what_a_colleague_made(self):
        self.env["ir.config_parameter"].set_param("pan_documents.versions", "2")
        one = self.make_file(self.make_folder(), content=b"0")
        self.put(one, b"1")
        theirs = one.with_user(self.staff())
        for number in range(2, 7):
            self.put(theirs, str(number).encode())
            self.env.invalidate_all()
        versions = one.pan_version_ids
        self.assertEqual([self.text(v) for v in versions], [b"5", b"4", b"1"])
        self.assertEqual(versions[-1].author_id, self.env.user)
        self.put(one, b"7")
        self.assertEqual([self.text(v) for v in one.pan_version_ids], [b"6", b"5"])

    def test_a_public_attachment_does_not_stay_open(self):
        """The picture of a product, moved to a closed folder."""
        _partner, one = self.record_file()
        one.attachment_id.write({"public": True, "access_token": "abc"})
        one.directory_id = self.make_folder("Closed")
        self.assertFalse(one.attachment_id)
        stored = self.env["ir.attachment"].search(
            [("res_model", "=", "dms.file"), ("res_id", "=", one.id)]
            + [("res_field", "=", "content_file")]
        )
        self.assertEqual(len(stored), 1)
        self.assertFalse(stored.public or stored.access_token)
        self.put(one, b"confidential")
        self.assertFalse(stored.exists().public)

    def test_the_file_of_a_record(self):
        partner, one = self.record_file()
        attachment = one.attachment_id
        attachment.public = True
        before = self.env["ir.attachment"].search_count(
            [("res_model", "=", "res.partner"), ("res_id", "=", partner.id)]
        )
        self.put(one, b"offer 2")
        self.assertEqual(one.attachment_id, attachment)
        self.assertEqual(attachment.raw, b"offer 2")
        version = one.pan_version_ids
        self.assertEqual(self.text(version), b"offer")
        stored = self.env["ir.attachment"].search(
            [("res_model", "=", version._name), ("res_field", "=", "content")]
        )
        self.assertFalse(any(stored.mapped("public")))
        self.assertEqual(
            before,
            self.env["ir.attachment"].search_count(
                [("res_model", "=", "res.partner"), ("res_id", "=", partner.id)]
            ),
            "Nothing extra in the chatter",
        )
        version.action_pan_restore()
        self.assertEqual(attachment.raw, b"offer")

    def test_who_opens_and_changes_them(self):
        staff = self.staff()
        folder = self.make_folder()
        group = self.env["dms.access.group"].create({"name": "Pay"})
        group.explicit_user_ids = False
        shut = self.make_file(folder, "shut.txt", pan_access_group_ids=group.ids)
        plain = self.make_file(folder)
        self.put(shut, b"two")
        self.put(plain, b"two")
        Version = self.env["pan.documents.version"].with_user(staff)
        self.assertEqual(Version.search([]).sudo(), plain.pan_version_ids)
        with self.assertRaises(AccessError):
            shut.pan_version_ids.with_user(staff).read(["name"])
        with self.assertRaises(AccessError):
            shut.pan_version_ids.with_user(staff).action_pan_restore()
        mine = plain.pan_version_ids.with_user(staff)
        self.assertTrue(mine.can_change)
        with self.assertRaises(AccessError):
            mine.write({"name": "x"})
        with self.assertRaises(AccessError):
            mine.unlink()
        plain.with_user(self.boss()).lock()
        mine.invalidate_recordset()
        self.assertFalse(mine.can_change)
        with self.assertRaises(AccessError):
            mine.action_pan_restore()
        with self.assertRaises(AccessError):
            mine.action_pan_delete()

    def test_nobody_types_a_version(self):
        one = self.make_file(self.make_folder())
        with self.assertRaises(AccessError):
            one.with_user(self.boss()).write(
                {"pan_version_ids": [(0, 0, {"name": "fake"})]}
            )

    def test_they_go_with_the_file(self):
        folder = self.make_folder()
        one = self.make_file(folder)
        self.put(one, b"two")
        self.assertFalse(one.copy().pan_version_ids)
        version = one.pan_version_ids
        stored = [("res_model", "=", version._name), ("res_id", "=", version.id)]
        stored.append(("res_field", "=", "content"))
        self.assertTrue(self.env["ir.attachment"].search(stored))
        folder.unlink()
        self.assertFalse(version.exists())
        self.assertFalse(self.env["ir.attachment"].search(stored))


@tagged("post_install", "-at_install")
class TestNewVersion(HttpCase):
    def post(self, dms_file, content):
        answer = self.url_open(
            "/pan_documents/new_version",
            data={"file_id": dms_file.id, "csrf_token": Request.csrf_token(self)},
            files={"ufile": ("a.txt", content)},
        )
        answer.raise_for_status()
        return json.loads(answer.text)[0]

    def test_upload_over_a_file(self):
        company = self.env["dms.directory"].search([("pan_role", "=", "company")])
        one = self.env["dms.file"].create(
            {"name": "a.txt", "directory_id": company.id, "content": b"b25l"}
        )
        self.authenticate("admin", "admin")
        self.assertNotIn("error", self.post(one, b"two"))
        one.invalidate_recordset()
        self.assertEqual(base64.b64decode(one.content), b"two")
        self.assertEqual(len(one.pan_version_ids), 1)
        version = one.pan_version_ids
        url = f"/web/content/pan.documents.version/{version.id}/content?download=true"
        self.assertEqual(self.url_open(url).content, b"one")
        one.locked_by = self.env.ref("base.user_root")
        self.assertIn("error", self.post(one, b"three"))
        one.invalidate_recordset()
        self.assertEqual(base64.b64decode(one.content), b"two")
