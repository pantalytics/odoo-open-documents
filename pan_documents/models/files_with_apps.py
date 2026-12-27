# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The trash and shortcuts for what the apps do with files: actions, PDF pages, a
zip, messages and the files of records.

What is in the trash is in use nowhere until it is restored. What is done with a
shortcut is done with the file it points to."""

from odoo import api, models
from odoo.exceptions import UserError


class DmsFile(models.Model):
    _inherit = "dms.file"

    def _pan_check_in_use(self):
        """Not in the trash, itself or the file it points to."""
        for one in self.sudo():
            if one.pan_trash_date or one.pan_shortcut_id.pan_trash_date:
                raise UserError(self.env._("%s is in the trash.", one.name))

    def _pan_originals(self):
        """These files, and for a shortcut the file it points to."""
        ids = [(one.sudo().pan_shortcut_id or one).id for one in self]
        return self.browse(dict.fromkeys(ids))

    @api.model
    def pan_file_actions(self, ids):
        files = self.browse(ids).exists()
        if any(files.sudo().mapped("pan_trash_date")):
            files.check_access("read")
            return {"actions": [], "pdf": False, "trash": True}
        found = super().pan_file_actions(ids)
        if found["pdf"]:
            folders = files._pan_originals().sudo().directory_id.sudo(self.env.su)
            found["pdf"] = all(folder._pan_may_add() for folder in folders)
        return dict(found, trash=False)

    def pan_run_action(self, action_id):
        self.check_access("read")
        self._pan_check_in_use()
        return super().pan_run_action(action_id)

    def _pan_run_on(self):
        return self._pan_originals()

    def pan_pdf_info(self):
        """The screen makes its plan with these ids: those of the files."""
        return super(DmsFile, self._pan_originals()).pan_pdf_info()

    def _pan_pdf_reader(self, content=None):
        self._pan_check_in_use()
        return super()._pan_pdf_reader(content)

    def pan_pdf_make(self, plan, originals="keep"):
        return super(DmsFile, self._pan_originals()).pan_pdf_make(plan, originals)

    def _pan_copies_for(self, record=None):
        self._pan_check_in_use()
        return super()._pan_copies_for(record)

    def pan_links(self):
        self.check_access("read")
        self._pan_check_in_use()
        return super().pan_links()

    def _pan_zip_entries(self, folder=None):
        if folder and folder.sudo().pan_trash_date:
            raise UserError(self.env._("This folder is in the trash."))
        self._pan_check_in_use()
        return super()._pan_zip_entries(folder)

    def _pan_zip_size(self):
        """A shortcut has no size of its own."""
        shortcuts = self.sudo().filtered("pan_shortcut_id")
        return super()._pan_zip_size() + sum(
            shortcuts.mapped(lambda one: one.pan_shortcut_id.size)
        )


class PanDocumentsApp(models.Model):
    _inherit = "pan.documents.app"

    def _pan_places(self, attachments):
        """What was moved out of the folder of its record stays out."""
        return super()._pan_places(
            attachments.filtered(lambda one: not one.sudo().pan_left_documents)
        )
