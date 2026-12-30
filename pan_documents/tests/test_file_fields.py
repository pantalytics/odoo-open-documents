# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import Form, HttpCase, tagged

from .common import DocumentsCase

CONTENT = base64.b64encode(b"hello")
PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9"
    "awAAAABJRU5ErkJggg=="
)


class TestFileFields(DocumentsCase):
    def _file(self, name="Plan.txt", **values):
        values.setdefault("directory_id", self.folder("purchases").id)
        if "pan_url" not in values and "attachment_id" not in values:
            values["content"] = CONTENT
        return self.File.create(dict(values, name=name))

    def _only_for(self, *users):
        return self.env["dms.access.group"].create(
            {
                "name": "Only " + ", ".join(u.login for u in users),
                "explicit_user_ids": [(6, 0, [u.id for u in users])],
            }
        )

    def test_link(self):
        link = self._file("Supplier portal", pan_url="https://example.com/portal")
        self.assertFalse(link.content)
        self.assertEqual(link.mimetype, "text/uri-list")
        with self.assertRaises(ValidationError):
            self._file("Bad", pan_url="javascript:alert(1)")

    def test_owner_is_the_uploader(self):
        user = self.user("docs_owner", "dms.group_dms_user")
        dms_file = self.File.with_user(user).create(
            {
                "name": "Mine.txt",
                "directory_id": self.folder("purchases").id,
                "content": CONTENT,
            }
        )
        self.assertEqual(dms_file.pan_owner_id, user)
        by_odoobot = self.File.with_user(self.env.ref("base.user_root"))
        self.assertFalse(
            by_odoobot.create(
                {
                    "name": "Mailed.txt",
                    "directory_id": self.folder("inbox").id,
                    "content": CONTENT,
                }
            ).pan_owner_id
        )

    def test_only_for_narrows(self):
        ann = self.user("docs_ann", "dms.group_dms_user")
        bob = self.user("docs_bob", "dms.group_dms_user")
        salary = self._file("Salary.txt", pan_access_group_ids=self._only_for(ann).ids)
        plain = self._file("Plain.txt")
        both = salary | plain
        search = [("id", "in", both.ids)]
        self.assertEqual(self.File.with_user(ann).search(search), both)
        self.assertEqual(self.File.with_user(bob).search(search), plain)
        with self.assertRaises(AccessError):
            salary.with_user(bob).read(["name", "content"])
        # The group can only read, the folder's group can write: read wins.
        with self.assertRaises(AccessError):
            salary.with_user(ann).write({"name": "Other.txt"})
        self.assertTrue(plain.with_user(bob).permission_write)

    def test_only_for_never_widens(self):
        outsider = self.user("docs_out", "base.group_user")
        dms_file = self._file(
            "Closed.txt", pan_access_group_ids=self._only_for(outsider).ids
        )
        self.assertFalse(
            self.File.with_user(outsider).search([("id", "=", dms_file.id)])
        )

    def test_linked_attachment_follows_the_file(self):
        """In a normal folder, whoever can open the file reads its content."""
        ann = self.user("docs_ann2", "dms.group_dms_user")
        attachment = self.env["ir.attachment"].create(
            {
                "name": "rates.txt",
                "raw": b"hello",
                "res_model": "ir.config_parameter",
                "res_id": self.env["ir.config_parameter"].search([], limit=1).id,
            }
        )
        dms_file = self._file("Rates.txt", attachment_id=attachment.id)
        self.assertFalse(dms_file.require_migration)
        self.assertEqual(dms_file.with_user(ann).content, CONTENT)
        # but she cannot point a file at an attachment she cannot read
        with self.assertRaises(AccessError):
            self.File.with_user(ann).create(
                {
                    "name": "Peek.txt",
                    "directory_id": self.folder("purchases").id,
                    "attachment_id": attachment.id,
                }
            )

    def test_adopted_attachment_is_not_copied(self):
        loose, on_record = self.env["ir.attachment"].create(
            [
                {"name": "a.txt", "raw": b"hello"},
                {
                    "name": "b.txt",
                    "raw": b"hello",
                    "res_model": "res.partner",
                    "res_id": self.env.user.partner_id.id,
                },
            ]
        )
        first = self._file("A.txt", attachment_id=False)
        second = self._file("B.txt", attachment_id=False)
        first._pan_adopt_attachment(loose.id)
        second._pan_adopt_attachment(on_record.id)
        self.env.invalidate_all()
        self.assertEqual((first | second).mapped("content"), [CONTENT, CONTENT])
        self.assertEqual((first.size, first.extension), (5, "txt"))
        self.assertFalse(first.attachment_id)
        self.assertEqual(second.attachment_id, on_record)
        self.assertEqual(on_record.res_model, "res.partner")
        self.assertFalse(first.require_migration or second.require_migration)
        # The bill keeps its PDF when its file here is deleted, also for
        # someone who may not change the bill.
        manager = self.user("docs_bin", "dms.group_dms_manager")
        second.with_user(manager).unlink()
        self.assertEqual(on_record.exists().raw, b"hello")

    def test_adopted_twice_is_two_files(self):
        attachment = self.env["ir.attachment"].create(
            {"name": "a.txt", "raw": b"hello"}
        )
        first = self._file("A.txt", attachment_id=False)
        second = self._file("B.txt", attachment_id=False)
        first._pan_adopt_attachment(attachment.id)
        second._pan_adopt_attachment(attachment.id)
        self.env.invalidate_all()
        self.assertFalse(second.attachment_id)
        first.unlink()
        self.assertEqual(second.exists().content, CONTENT)

    def test_no_way_around_the_attachment_check(self):
        """A file shows its content to whoever opens the file, so pointing one
        at an attachment you may not read is refused, whichever way."""
        user = self.user("docs_curious", "base.group_user,dms.group_dms_user")
        secret = self.env["ir.attachment"].create(
            {
                "name": "secret.txt",
                "raw": b"secret",
                "res_model": "ir.config_parameter",
                "res_id": self.env["ir.config_parameter"].search([], limit=1).id,
            }
        )
        File = self.File.with_user(user)
        values = {"name": "x.txt", "directory_id": self.folder("purchases").id}
        with self.assertRaises(AccessError):
            File.create(dict(values, attachment_id=secret.id))
        with self.assertRaises(AccessError):
            File.new(dict(values, attachment_id=secret.id)).content  # noqa: B018
        self.env["ir.default"].with_user(user).set(
            "dms.file", "attachment_id", secret.id, user_id=True
        )
        with self.assertRaises(AccessError):
            File.create(values)

    def test_adopted_preview(self):
        picture = self.env["ir.attachment"].create({"name": "small", "raw": PIXEL})
        dms_file = self._file("Scan.pdf")
        dms_file._pan_adopt_preview(picture.id)
        self.assertEqual(base64.b64decode(dms_file.image_128), PIXEL)
        self.assertEqual(base64.b64decode(dms_file.image_1920), PIXEL)

    def test_adopted_address(self):
        Alias = self.env["mail.alias"]
        partner = self.env["ir.model"]._get_id("res.partner")
        old, taken = Alias.create(
            [
                {"alias_name": "scans", "alias_model_id": partner},
                {"alias_name": "sales-in", "alias_model_id": partner},
            ]
        )
        folder = self.folder("purchases")
        domain = old.alias_domain_id.id
        self.assertFalse(
            folder._pan_adopt_address(old.id, "sales-in", "employees", domain)
        )
        self.assertEqual(taken.alias_name, "sales-in")
        self.assertTrue(folder._pan_adopt_address(old.id, "scans", "gone", domain))
        self.assertFalse(old.alias_name)
        self.assertEqual(folder.alias_name, "scans")
        self.assertEqual(folder.alias_process, "files")
        self.assertEqual(folder.alias_contact, "followers")

    def test_link_in_a_record_folder(self):
        partner = self.company("Linked Ltd")
        attachments = [("res_model", "=", "res.partner"), ("res_id", "=", partner.id)]
        link = self._file(
            "Webshop",
            directory_id=self.folder_of(partner).id,
            pan_url="https://example.com",
            content=False,
        )
        self.assertFalse(link.attachment_id)
        self.assertFalse(self.env["ir.attachment"].search(attachments))

    def test_new_file_keeps_the_chosen_folder(self):
        folder = self.folder("purchases")
        model = self.File.with_context(default_directory_id=folder.id)
        form = Form(model, "dms.view_dms_file_form")
        self.assertEqual(form.directory_id, folder)

    def test_same_name_refused(self):
        self._file("Twice.txt")
        with self.assertRaises(ValidationError):
            self._file("Twice.txt")

    def test_button_brings_older_attachments(self):
        partner = self.company("Older Files Ltd")
        attachment = (
            self.env["ir.attachment"]
            .with_context(dms_file=True)
            .create(
                {
                    "name": "a/b.txt",
                    "raw": b"hello",
                    "res_model": "res.partner",
                    "res_id": partner.id,
                }
            )
        )
        files = self.File.search([("attachment_id", "=", attachment.id)])
        self.assertFalse(files)
        partner.action_pan_documents()
        partner.action_pan_documents()
        files = self.File.search([("attachment_id", "=", attachment.id)])
        self.assertEqual(files.mapped("name"), ["a-b.txt"])
        self.assertEqual(files.directory_id, self.folder_of(partner))


@tagged("post_install", "-at_install")
class TestSharedFolder(HttpCase):
    def test_folder_link_leaves_out_restricted_files(self):
        folder = self.env["dms.directory"].search([("pan_role", "=", "purchases")])
        folder._portal_ensure_token()
        group = self.env["dms.access.group"].create(
            {"name": "Nobody else", "explicit_user_ids": [(5, 0, 0)]}
        )
        files = self.env["dms.file"].create(
            [
                {
                    "name": "Open.txt",
                    "directory_id": folder.id,
                    "content": CONTENT,
                },
                {
                    "name": "Closed.txt",
                    "directory_id": folder.id,
                    "content": CONTENT,
                    "pan_access_group_ids": [(6, 0, group.ids)],
                },
            ]
        )
        token = folder.access_token
        page = self.url_open(f"/my/dms/directory/{folder.id}?access_token={token}").text
        self.assertIn("Open.txt", page)
        self.assertNotIn("Closed.txt", page)
        url = "/my/dms/file/%s/download?access_token=%s"
        self.assertEqual(self.url_open(url % (files[0].id, token)).content, b"hello")
        self.assertNotEqual(self.url_open(url % (files[1].id, token)).content, b"hello")
