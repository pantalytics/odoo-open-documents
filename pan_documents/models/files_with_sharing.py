# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Trash, shortcuts and versions for what is shared: with a person, by a link, and
the place of a file somebody was asked for.

What is in the trash is shared with nobody. The shares stay, so they work again
when it is restored. A shortcut is not shared itself: its file is."""

from odoo import api, models
from odoo.exceptions import UserError
from odoo.fields import Domain
from odoo.tools import SQL


class DmsSecurityMixin(models.AbstractModel):
    _inherit = "dms.security.mixin"

    def _pan_share_problem(self, role):
        if self.sudo().pan_trash_date:
            return self.env._("%s is in the trash.", self.sudo().name)
        return super()._pan_share_problem(role)

    @api.model
    def _get_permission_domain(self, operator, value, operation):
        """The trash is for colleagues: a customer finds nothing in it."""
        domain = Domain(super()._get_permission_domain("in", [True], operation))
        if not self.sudo(False).env.su and self.env.user.share:
            domain &= Domain("pan_trash_date", "=", False)
        return domain if operator == "in" else ~domain

    @api.model
    def _pan_folders_shared(self, operation):
        """A folder in the trash is not open by a share in person."""
        folders = super()._pan_folders_shared(operation)
        if folders is None:
            return None
        self.env["dms.directory"].flush_model(["active"])
        return SQL("(SELECT id FROM dms_directory WHERE active AND id IN %s)", folders)

    @api.model
    def _pan_shared_with_me_domain(self):
        return super()._pan_shared_with_me_domain() | Domain(
            "pan_shared_with_me", "=", True
        )


class DmsFile(models.Model):
    _inherit = "dms.file"

    @api.model
    def _pan_shared_with_me_domain(self):
        """Also what is in a folder that is shared with the user."""
        domain = super()._pan_shared_with_me_domain()
        folders = self._pan_folders_shared("read")
        if folders is not None:
            domain |= Domain("directory_id", "in", folders)
        return domain

    # -- shortcuts ---------------------------------------------------------

    def _pan_share_problem(self, role):
        if self.sudo().pan_shortcut_id:
            return self.env._("This is a shortcut. Share the file it points to.")
        return super()._pan_share_problem(role)

    @api.depends_context("uid")
    def _compute_pan_may_share(self):
        shortcuts = self.filtered(lambda one: one.sudo().pan_shortcut_id)
        for one in shortcuts:
            one.pan_may_share = one._pan_originals().pan_may_share
        return super(DmsFile, self - shortcuts)._compute_pan_may_share()

    def action_pan_share(self):
        self.ensure_one()
        self.check_access("read")
        return super(DmsFile, self._pan_originals()).action_pan_share()

    def get_portal_url(self, *args, **kwargs):
        self.ensure_one()
        self.check_access("read")
        return super(DmsFile, self._pan_originals()).get_portal_url(*args, **kwargs)

    # -- the place of a file somebody was asked for ------------------------

    def unlink(self):
        """Emptied out of the trash, nobody can send it any more. A place that is
        deleted otherwise is made again when the file comes."""
        self.check_access("unlink")
        trashed = self.sudo().filtered("pan_trash_date")
        if trashed:
            waiting = trashed.pan_request_ids.filtered(lambda r: r.state == "open")
            waiting.file_id = False
            for one in waiting:
                one._pan_close("cancelled")
        return super().unlink()


class PanDocumentsRequest(models.Model):
    _inherit = "pan.documents.request"

    def _pan_in_trash(self):
        """What holds the link up: its place, or the folder without one."""
        one = self.sudo()
        place = one.file_id or (not one.res_model and one.directory_id)
        return place if place and place.pan_trash_date else None

    def _pan_check_not_in_trash(self):
        for one in self:
            trashed = one._pan_in_trash()
            if trashed:
                raise UserError(self.env._("%s is in the trash.", trashed.name))

    def _pan_link_runs(self):
        return super()._pan_link_runs() and not self._pan_in_trash()

    def _pan_remind(self):
        self._pan_check_not_in_trash()
        return super()._pan_remind()

    def _pan_make_place(self):
        folder = self._pan_folder()
        if folder.pan_trash_date:
            raise UserError(self.env._("%s is in the trash.", folder.name))
        return super()._pan_make_place()
