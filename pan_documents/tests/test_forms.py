# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Files, folders and storages saved in their forms, which ask for the size of
the content and not for the content."""

import base64
import io

from PIL import Image

from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import Form

from .common import DocumentsCase


def picture(color):
    stream = io.BytesIO()
    Image.new("RGB", (40, 30), color).save(stream, "PNG")
    return stream.getvalue()


# Of a length that is no base64 once it is told as "1.96 Kb".
CONTENTS = {
    "a.txt": (b"plan " * 400, "txt", "text/plain"),
    "a.png": (picture("red"), "png", "image/png"),
    "a.pdf": (b"%PDF-1.4 " + b"x" * 2000, "pdf", "application/pdf"),
    "plain": (b"no extension " * 200, "txt", "text/plain"),
}
SPEC = {
    "name": {},
    "extension": {},
    "mimetype": {},
    "size": {},
    "human_size": {},
    "content": {},
}


class TestForms(DocumentsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        groups = "base.group_user,base.group_partner_manager,dms.group_dms_user"
        cls.maker = cls.user(cls, "fm_maker", groups)
        cls.manager = cls.user(cls, "fm_manager", "dms.group_dms_manager")
        everyone = cls.folder(cls, "company").complete_group_ids
        cls.folders = {
            save_type: cls.Directory.create(
                {
                    "name": f"In {save_type}",
                    "is_root_directory": True,
                    "storage_id": cls.env["dms.storage"]
                    .create({"name": save_type, "save_type": save_type})
                    .id,
                    "group_ids": [Command.set(everyone.ids)],
                }
            )
            for save_type in ("file", "database")
        }
        cls.customer = cls.company(cls, "Form customer")
        cls.folders["attachment"] = cls.setup._pan_folder_of(cls.customer)

    def files(self):
        for folder in self.folders.values():
            for name, (content, extension, mimetype) in CONTENTS.items():
                dms_file = self.File.with_user(self.maker).create(
                    {
                        "name": name,
                        "directory_id": folder.id,
                        "content": base64.b64encode(content),
                    }
                )
                self.settle()
                yield dms_file, content, extension, mimetype

    def settle(self):
        self.env.flush_all()
        self.env.invalidate_all()

    def is_whole(self, dms_file, content, mimetype):
        self.settle()
        self.assertEqual(base64.b64decode(dms_file.content), content)
        self.assertEqual((dms_file.size, dms_file.mimetype), (len(content), mimetype))
        self.assertEqual(bool(dms_file.image_1920), mimetype == "image/png")

    def test_renamed_in_the_form(self):
        for dms_file, content, extension, mimetype in self.files():
            for name in ("x.pdf", "x", dms_file.name):
                name = f"{dms_file.id} {name}"
                (got,) = dms_file.web_save({"name": name}, SPEC)
                self.assertEqual(got["name"], name)
                self.assertEqual(got["mimetype"], mimetype)
                self.assertEqual(got["size"], len(content))
                ends = name.rpartition(".")[2] if "." in name else extension
                self.assertEqual(got["extension"], ends)
                self.is_whole(dms_file, content, mimetype)

    def test_other_content_in_the_form(self):
        new = picture("blue") + b" " * 9
        for sizes in ({}, {"bin_size": True}):
            for dms_file, _content, _extension, _mimetype in self.files():
                spec = dict(SPEC, image_128={})
                values = {"content": base64.b64encode(new).decode()}
                (got,) = dms_file.with_context(**sizes).web_save(values, spec)
                self.assertEqual(got["mimetype"], "image/png")
                self.assertEqual(got["size"], len(new))
                self.assertTrue(got["image_128"])
                self.is_whole(dms_file, new, "image/png")
                dms_file.sudo().unlink()

    def test_a_new_file_in_the_form(self):
        content = CONTENTS["a.txt"][0]
        for sizes in ({}, {"bin_size": True}):
            for folder in self.folders.values():
                File = self.File.with_user(self.maker).with_context(**sizes)
                values = {"name": f"new{len(sizes)}.txt", "directory_id": folder.id}
                values["content"] = base64.b64encode(content).decode()
                (got,) = File.web_save(values, SPEC)
                self.assertEqual((got["extension"], got["size"]), ("txt", 2000))
                self.is_whole(self.File.browse(got["id"]), content, "text/plain")

    def test_moved_in_the_form(self):
        """From a customer's folder: it gets content of its own."""
        for dms_file, content, _extension, mimetype in self.files():
            to = self.folder("inbox")
            dms_file.with_context(bin_size=True).web_save(
                {"directory_id": to.id, "name": f"{dms_file.id}.x"}, SPEC
            )
            self.is_whole(dms_file, content, mimetype)

    def test_a_picture_of_a_folder(self):
        folder = self.folders["file"].with_user(self.maker)
        image = base64.b64encode(picture("green")).decode()
        spec = {"name": {}, "image_1920": {}, "image_128": {}, "icon_url": {}}
        folder.web_save({"image_1920": image}, spec)
        (got,) = folder.web_save({"name": "With a picture"}, spec)
        self.assertIn("image_128", got["icon_url"])
        self.settle()
        self.assertTrue(base64.b64decode(folder.image_1920).startswith(b"\x89PNG"))

    def test_a_customer_in_the_form(self):
        """The folder of a contact that had files is made on saving."""
        person = self.env["res.partner"].create({"name": "Form person"})
        content = CONTENTS["a.pdf"][0]
        person.message_post(body="x", attachments=[("offer.pdf", content)])
        self.settle()
        partner = person.with_user(self.maker)
        spec = {"name": {}, "image_1920": {}, "is_company": {}}
        image = base64.b64encode(picture("green")).decode()
        partner.with_context(bin_size=True).web_save(
            {"is_company": True, "name": "Form company", "image_1920": image}, spec
        )
        partner.action_pan_documents()
        dms_file = self.folder_of(person).file_ids
        self.assertEqual(dms_file.name, "offer.pdf")
        self.is_whole(dms_file, content, "application/pdf")

    def test_storages_of_a_manager(self):
        """Also of one who does not manage the access rights of Odoo."""
        self.assertFalse(self.manager.has_group("base.group_erp_manager"))
        Storage = self.env["dms.storage"].with_user(self.manager)
        for save_type in ("file", "database", "attachment"):
            with self.subTest(save_type):
                with Form(Storage) as form:
                    form.name = f"Ours {save_type}"
                    form.save_type = save_type
                storage = form.record
                self.assertEqual(storage.save_type, save_type)
                self.settle()
                with Form(storage) as form:
                    form.name = f"Theirs {save_type}"
                self.assertEqual(storage.name, f"Theirs {save_type}")
        for storage in Storage.search([]):
            Form(storage)
        shown = {
            user: "model_ids" in Storage.with_user(user).get_view()["arch"]
            for user in (self.manager, self.env.ref("base.user_admin"))
        }
        self.assertEqual(list(shown.values()), [False, True])

    def test_what_a_manager_configures(self):
        """The forms under Configuration, and the folders of each storage."""
        for model in ("dms.tag", "dms.category", "dms.access.group", "dms.directory"):
            Model = self.env[model].with_user(self.manager)
            with self.subTest(model):
                if model != "dms.directory":
                    with Form(Model) as form:
                        form.name = "Of the manager"
                    self.settle()
                    with Form(form.record) as form:
                        form.name = "Of the manager 2"
                for record in Model.search([], limit=20):
                    Form(record)

    def test_a_star_of_ones_own(self):
        """Reading a folder is enough for it."""
        readers = self.env["dms.access.group"].create(
            {"name": "Readers", "explicit_user_ids": [Command.set(self.maker.ids)]}
        )
        folders = [
            self.Directory.create(
                {
                    "name": name,
                    "parent_id": self.folder("company").id,
                    "inherit_group_ids": False,
                    "group_ids": [Command.set(groups)],
                }
            ).with_user(self.maker)
            for name, groups in (("Rules", readers.ids), ("Pay", []))
        ]
        self.settle()
        folder, closed = folders
        self.assertFalse(folder.permission_write)
        folder.toggle_starred()
        self.assertTrue(folder.starred)
        self.assertEqual(folder.sudo().user_star_ids, self.maker)
        folder.write({"starred": False})
        self.assertFalse(folder.starred)
        for way in (
            lambda: folder.write({"starred": True, "name": "Mine"}),
            lambda: closed.write({"starred": True}),
        ):
            with self.assertRaises(AccessError), self.env.cr.savepoint():
                way()
