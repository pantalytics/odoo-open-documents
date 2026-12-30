# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64

from .common import DocumentsCase


class FilesCase(DocumentsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.desk = cls.Directory.search([("pan_role", "=", "company")])

    def make_folder(self, name="Desk", parent=None, **values):
        parent = parent or self.desk
        return self.Directory.create(dict(values, name=name, parent_id=parent.id))

    def make_file(self, folder, name="a.txt", content=b"one", **values):
        content = base64.b64encode(content)
        return folder.env["dms.file"].create(
            dict(values, name=name, directory_id=folder.id, content=content)
        )

    def staff(self, login="staff"):
        """A user of Documents: may add and change, not delete."""
        return self.user(login, "base.group_user,dms.group_dms_user")

    def boss(self, login="boss"):
        return self.user(login, "base.group_user,dms.group_dms_manager")

    def text(self, dms_file):
        dms_file.invalidate_recordset(["content"])
        return base64.b64decode(dms_file.with_context(bin_size=False).content)

    def record_file(self, name="offer.txt", content=b"offer"):
        partner = self.company()
        partner.message_post(body="x", attachments=[(name, content)])
        files = self.File.search([("directory_id", "=", self.folder_of(partner).id)])
        return partner, files
