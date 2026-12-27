# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The trash, for files and for folders with all that is in them.

In the trash means: `pan_trash_date` is set and `active` is off, so it is in no
list, no link opens it and its name is free. Only the actions here do that. A
file that is only archived, also from before there was a trash, has no date and is
never emptied away, as long as its folder is not: a folder goes with all that is in
it, and what was archived in it is archived again when the folder is restored.
`pan_trashed_with_id` is the folder whose trashing took it
along: restoring that folder brings it back.

`active` on a folder has no `pan_` in front: Odoo leaves out what is not active
only under that name, and so do the searches of dms.

A file that is the attachment of a record stays that until it is deleted for good:
the chatter keeps it. The folder of a record itself is not put in the trash.

A cloud drive (`pan.documents.storage.provider`) holds nothing that is in the
trash: it is told to delete, and gets the file again when it is restored.

`unlink` deletes for good, as before.
"""

import logging
from datetime import timedelta

from odoo import api, fields, models
from odoo.addons.dms.tools.file import unique_name
from odoo.addons.mail.tools.alias_error import AliasError
from odoo.exceptions import AccessError, UserError, ValidationError

from .files_settings import TRASH_DAYS, whole_number
from .languages import office

_logger = logging.getLogger(__name__)

NOT_TRASHED = {
    "pan_trash_date": False,
    "pan_trashed_with_id": False,
}


class DmsSecurityMixin(models.AbstractModel):
    _inherit = "dms.security.mixin"

    pan_trash_date = fields.Datetime(
        string="In the trash since",
        copy=False,
        readonly=True,
        index="btree_not_null",
    )
    pan_trashed_with_id = fields.Many2one(
        "dms.directory",
        string="In the trash with",
        copy=False,
        readonly=True,
        index="btree_not_null",
        ondelete="set null",
    )
    pan_can_trash = fields.Boolean(compute="_compute_pan_can_trash")

    @api.depends_context("uid")
    def _compute_pan_can_trash(self):
        allowed = self._origin._pan_may_trash()
        for one in self:
            one.pan_can_trash = one._origin in allowed

    def _pan_may_trash(self):
        """Who may delete it, and who added it themselves and may change it. Not
        by a share in person: that does not open the trash to restore it."""
        allowed = self._filtered_access("unlink")
        own = (self - allowed).filtered(
            lambda one: one.sudo().create_uid == self.env.user
        )
        return allowed | own._filtered_access("write")._pan_own("write")

    def _pan_check_may_trash(self):
        refused = self - self._pan_may_trash()
        if refused:
            raise AccessError(
                self.env._(
                    "You do not have the right to delete: %s.",
                    ", ".join(refused.sudo()[:5].mapped("name")),
                )
            )

    def _pan_note(self, text):
        for one in self:
            one.sudo()._message_log(body=text)

    @api.model
    def _pan_trashed(self, domain):
        everything = self.sudo().with_context(active_test=False)
        return everything.search([("pan_trash_date", "!=", False), *domain])


class DmsFile(models.Model):
    _inherit = "dms.file"

    pan_trash_archived = fields.Boolean(
        string="Archived before the trash", copy=False, readonly=True
    )

    @property
    def _pan_follow_fields(self):
        return super()._pan_follow_fields | {*NOT_TRASHED, "pan_trash_archived"}

    def _pan_provider_name(self):
        """None in the trash. Unless the drive was down when it went there: then
        it still has the file, and hears of the delete later."""
        dms_file = self.sudo()
        if dms_file.pan_trash_date and not dms_file.pan_remote_ref:
            return None
        return super()._pan_provider_name()

    @api.constrains("directory_id", "active")
    def _check_pan_folder_in_trash(self):
        for dms_file in self.sudo():
            if not dms_file.pan_trash_date and dms_file.directory_id.pan_trash_date:
                raise ValidationError(self.env._("This folder is in the trash."))

    def copy_data(self, default=None):
        vals_list = super().copy_data(default)
        for dms_file, vals in zip(self, vals_list, strict=True):
            if dms_file.sudo().pan_trash_date:
                vals.pop("active", None)
        return vals_list

    def write(self, vals):
        if vals.get("active") and not self.env.context.get("pan_provider_echo"):
            self.filtered(lambda f: f.sudo().pan_trash_date).action_pan_restore()
        return super().write(vals)

    def action_pan_trash(self):
        self.check_access("read")
        files = self.filtered(lambda f: not f.sudo().pan_trash_date)
        files._pan_check_may_trash()
        shortcuts = files.sudo().filtered("pan_shortcut_id").sudo(self.env.su)
        shortcuts.sudo().unlink()
        files -= shortcuts
        files._pan_put_in_trash()
        files._pan_note(office(self.env)._("Moved to the trash."))
        return True

    def _pan_put_in_trash(self, folder=None, now=None):
        files = self.sudo().with_context(active_test=False)
        files |= files.search(
            [("pan_shortcut_id", "in", files.ids), ("pan_trash_date", "=", False)]
        )
        if not files:
            return
        for name, there in files._pan_by_provider().items():
            for dms_file in there:
                ok, _result = dms_file._pan_call(name, "_delete")
                if ok:
                    dms_file._pan_echo({"pan_remote_ref": False})
        files.filtered(lambda f: not f.active)._pan_echo({"pan_trash_archived": True})
        files._pan_echo(
            {
                "active": False,
                "pan_trash_date": now or fields.Datetime.now(),
                "pan_trashed_with_id": folder.id if folder else False,
            }
        )

    def action_pan_restore(self):
        self.check_access("write")
        files = self.filtered(lambda f: f.sudo().pan_trash_date)
        files.sudo().directory_id.sudo(self.env.su)._pan_bring_back()
        files._pan_take_out_of_trash()
        files._pan_note(office(self.env)._("Restored from the trash."))
        return True

    def _pan_take_out_of_trash(self):
        """Their folders are there again. A shortcut comes and goes with the file
        it points to."""
        files = self.sudo().with_context(active_test=False)
        files |= files.search(
            [
                ("pan_shortcut_id", "in", files.ids),
                ("pan_trash_date", "!=", False),
                ("directory_id.pan_trash_date", "=", False),
            ]
        )
        files = files.filtered(
            lambda f: f.pan_shortcut_id in files or not f.pan_shortcut_id.pan_trash_date
        ).with_context(pan_provider_echo=True)
        back = files.filtered(lambda f: not f.pan_trash_archived)
        back._pan_restore_names()
        files.write(dict(NOT_TRASHED, pan_trash_archived=False))
        back.write({"active": True})
        files.with_context(pan_provider_echo=False)._pan_upload()

    def _pan_delete_for_good(self):
        self.unlink()

    def unlink(self):
        """The shortcuts to a file go with it."""
        self.check_access("unlink")
        shortcuts = (
            self.sudo()
            .with_context(active_test=False)
            .search([("pan_shortcut_id", "in", self.ids), ("id", "not in", self.ids)])
        )
        if shortcuts:
            shortcuts.unlink()
        return super().unlink()


class DmsDirectory(models.Model):
    _inherit = "dms.directory"

    active = fields.Boolean(default=True, copy=False, readonly=True)

    @property
    def _pan_follow_fields(self):
        return super()._pan_follow_fields | {*NOT_TRASHED, "active"}

    @api.model
    def default_get(self, fields):
        """No default for what nobody fills in, but every folder begins like this."""
        res = super().default_get(fields)
        if "active" in fields:
            res["active"] = True
        return res

    @api.constrains("parent_id", "active")
    def _check_pan_folder_in_trash(self):
        for folder in self.sudo():
            if not folder.pan_trash_date and folder.parent_id.pan_trash_date:
                raise ValidationError(self.env._("This folder is in the trash."))

    @api.constrains("name")
    def _check_name(self):
        """The name of a folder in the trash is free."""
        return super(DmsDirectory, self.filtered("active"))._check_name()

    def _compute_size(self):
        trashed = self.filtered("pan_trash_date").with_context(active_test=False)
        super(DmsDirectory, trashed)._compute_size()
        return super(DmsDirectory, self - trashed)._compute_size()

    # -- in and out --------------------------------------------------------

    def _pan_check_not_kept(self):
        """What belongs to something else is not put in the trash: the folder
        of a record would be made again with the next file."""
        for folder in self.sudo():
            if folder.res_id or folder.storage_id.pan_role == "records":
                raise UserError(
                    self.env._(
                        "%s is the folder of a customer, project or order: it "
                        "stays where it is.",
                        folder.name,
                    )
                )
            if folder.pan_personal_user_id:
                raise UserError(
                    self.env._("%s is someone's own folder: it stays.", folder.name)
                )

    def _pan_check_may_trash_all(self):
        """(the topmost of these, all folders in them, all files in those), after
        a look whether the user may delete each of them."""
        tops = self.sudo().filtered(lambda f: not f.pan_trash_date)
        paths = tuple(tops.mapped("parent_path"))
        tops = tops.filtered(
            lambda f: (
                not any(
                    f.parent_path != p and f.parent_path.startswith(p) for p in paths
                )
            )
        )
        folders = tops.search([("id", "child_of", tops.ids)])
        files = self.env["dms.file"].sudo().with_context(active_test=False)
        files = files.search(
            [("directory_id", "in", folders.ids), ("pan_trash_date", "=", False)]
        )
        for inside, above in ((files, "directory_id"), (folders - tops, "parent_id")):
            seen = inside.sudo(self.env.su)._filtered_access("read")
            hidden = inside - seen.sudo()
            if hidden:
                raise UserError(
                    self.env._(
                        "%s holds files or folders you cannot open, so you cannot "
                        "delete it.",
                        ", ".join(hidden[above].mapped("name")),
                    )
                )
        files.sudo(self.env.su)._pan_check_may_trash()
        folders.sudo(self.env.su)._pan_check_may_trash()
        return tops, folders, files

    def action_pan_trash(self):
        self.check_access("read")
        inside = [("id", "child_of", self.ids)]
        self.sudo().search(inside)._pan_check_not_kept()
        tops, folders, files = self._pan_check_may_trash_all()
        now = fields.Datetime.now()
        values = {"active": False, "pan_trash_date": now}
        for top in tops:
            inside = folders.filtered(
                lambda f, top=top: f.parent_path.startswith(top.parent_path)
            )
            files.filtered(
                lambda f, inside=inside: f.directory_id in inside
            )._pan_put_in_trash(top, now)
            (inside - top).write(dict(values, pan_trashed_with_id=top.id))
            top.write(values)
        tops._pan_note(office(self.env)._("Moved to the trash."))
        return True

    def action_pan_restore(self):
        """The folder with what went into the trash with it, where it was."""
        self.check_access("write")
        for folder in self.sudo():
            if not folder.pan_trash_date:
                continue  # it came back with the one before
            group = folder.pan_trashed_with_id or folder
            with_it = [("pan_trashed_with_id", "=", group.id)]
            inside = self._pan_trashed([("id", "child_of", folder.id), *with_it])
            files = self.env["dms.file"]._pan_trashed(
                [("directory_id", "child_of", folder.id), *with_it]
            )
            folder.sudo(self.env.su)._pan_bring_back()
            inside.filtered("pan_trash_date").write(dict(NOT_TRASHED, active=True))
            files._pan_take_out_of_trash()
            folder._pan_note(office(self.env)._("Restored from the trash."))
        return True

    def _pan_bring_back(self):
        """These folders and the ones they are in, without what else is in them.
        So a file always comes back where it was, for the same people."""
        chain = self.browse().sudo()
        for folder in self.sudo():
            while folder.pan_trash_date and folder not in chain:
                chain |= folder
                folder = folder.parent_id
        if not chain:
            return
        mine = chain.sudo(self.env.su)
        if mine - mine._filtered_access("write"):
            raise UserError(
                self.env._(
                    "The folder it was in is in the trash, and you do not have the "
                    "right to restore that."
                )
            )
        groups = chain | chain.pan_trashed_with_id
        for folder in chain.sorted(lambda f: len(f.parent_path.split("/"))):
            siblings = [("parent_id", "=", folder.parent_id.id)]
            if folder.is_root_directory:
                siblings.append(("storage_id", "=", folder.storage_id.id))
            there = folder.with_context(active_test=True)
            names = there.search(siblings).mapped("name")
            folder.write(
                dict(NOT_TRASHED, active=True, name=unique_name(folder.name, names))
            )
        self._pan_regroup_trash(groups)

    @api.model
    def _pan_regroup_trash(self, groups):
        """What stays behind when a folder comes back without it is in the trash
        by itself, with what is below it."""
        left = [("pan_trashed_with_id", "in", groups.ids)]
        folders = self._pan_trashed(left)
        for folder in folders.sorted(lambda f: len(f.parent_path.split("/"))):
            above = folder.parent_id
            folder.pan_trashed_with_id = above.pan_trash_date and (
                above.pan_trashed_with_id or above
            )
        files = self.env["dms.file"]._pan_trashed(left)
        for folder, inside in files.grouped("directory_id").items():
            group = folder.pan_trash_date and (folder.pan_trashed_with_id or folder)
            inside._pan_echo({"pan_trashed_with_id": group and group.id})

    # -- emptied by a cron -------------------------------------------------

    @api.model
    def _pan_empty_trash(self):
        """Delete what is in the trash longer than the setting says. 0: never."""
        days = whole_number(self.env, *TRASH_DAYS)
        if days <= 0:
            return
        before = fields.Datetime.now() - timedelta(days=days)
        due = [("pan_trash_date", "<", before), ("pan_trashed_with_id", "=", False)]
        todo = [
            (model, one_id)
            for model in ("dms.file", "dms.directory")
            for one_id in self.env[model]._pan_trashed(due).ids
        ]
        progress = self.env["ir.cron"]._commit_progress
        progress(remaining=len(todo))
        for model, one_id in todo:
            one = self.env[model].sudo().with_context(active_test=False)
            one = one.search([("id", "=", one_id), *due])
            try:
                with self.env.cr.savepoint():
                    one._pan_delete_for_good()
            except Exception:
                # One that cannot go must not keep the others.
                _logger.exception(
                    "Documents Pro: %s %s stays in the trash", model, one_id
                )
            if not progress(1):
                break

    def _pan_delete_for_good(self):
        """A file added while a colleague put its folder in the trash is not in
        the trash: its folder comes back for it."""
        File = self.env["dms.file"].with_context(active_test=False)
        for folder in self:
            alive = [("pan_trash_date", "=", False)]
            files = File.search([("directory_id", "child_of", folder.id), *alive])
            folders = self.search([("id", "child_of", folder.id), *alive])
            if files or folders:
                (files.directory_id | folders.parent_id)._pan_bring_back()
            else:
                folder.unlink()

    # -- links and mail ----------------------------------------------------

    def _pan_link_opens(self, token_folder):
        """Also not when a folder in between is in the trash: then this one is."""
        return not self.sudo().pan_trash_date and super()._pan_link_opens(token_folder)

    def _alias_get_error(self, message, message_dict, alias):
        """Its address takes no mail while the folder is in the trash."""
        folders = self._pan_trashed([("alias_id", "=", alias.id)])
        if folders:
            return AliasError(
                "error_pan_documents_trash", self.env._("This folder is in the trash.")
            )
        return super()._alias_get_error(message, message_dict, alias)

    def _pan_mail_refused(self, msg_dict):
        return bool(self.sudo().pan_trash_date) or super()._pan_mail_refused(msg_dict)
