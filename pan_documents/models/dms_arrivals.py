# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Files that somebody outside puts in a folder: by its link, in the portal, or
by mail to its address. And what the folder does with each of them."""

import base64
from collections import namedtuple
from datetime import timedelta

from markupsafe import Markup

from odoo import api, fields, models
from odoo.fields import Command, Domain
from odoo.tools import SQL, html_sanitize

from .languages import office

# At a time, and in a folder on one day.
FILES_AT_ONCE = 20
FILES_A_DAY = "pan_documents.uploads_a_day"
# Who may add files: who they are, and who the files are of.
Right = namedtuple("Right", "partner owner")


class DmsDirectory(models.Model):
    _inherit = "dms.directory"

    pan_arrival_activity_type_id = fields.Many2one(
        "mail.activity.type", string="Create Activity", ondelete="set null"
    )
    pan_arrival_user_id = fields.Many2one(
        "res.users",
        string="Assigned to",
        domain="[('share', '=', False)]",
        ondelete="set null",
        help="Empty: the owner of the folder.",
    )
    pan_arrival_days = fields.Integer(string="Due in Days")
    pan_arrival_tag_ids = fields.Many2many(
        "dms.tag",
        "pan_dms_directory_arrival_tag_rel",
        "directory_id",
        "tag_id",
        string="Tags for Incoming Files",
    )
    pan_mail_body = fields.Boolean(
        string="Keep Emails without Attachment",
        help="The text of the email becomes a file.",
    )
    pan_uploads = fields.Integer(
        "Uploads by Link", copy=False, readonly=True, groups=fields.NO_ACCESS
    )
    pan_uploads_since = fields.Datetime(
        "Uploads by Link since", copy=False, readonly=True, groups=fields.NO_ACCESS
    )

    pan_may_add = fields.Boolean("May add files", compute="_compute_pan_may_add")

    @property
    def _pan_follow_fields(self):
        return super()._pan_follow_fields | {"pan_uploads", "pan_uploads_since"}

    # -- by the portal or a link -------------------------------------------

    def _pan_upload_right(self, access_token=None):
        """Who adds files here in the portal, or None when this visitor may not."""
        self.ensure_one()
        folder = self.sudo().exists()
        if not folder or folder._pan_of_record() or folder.pan_trash_date:
            return None
        user = self.env.user
        partner = user.partner_id if not user._is_public() else self.env["res.partner"]
        if not access_token:
            return self._pan_upload_right_of_user()
        if not self.check_access_token(access_token):
            return None
        row = self.env["pan.documents.access"]._pan_of_token(access_token)
        if row:
            if row.role != "edit":
                return None
            return Right(row.partner_id, self._pan_first_colleague(row.shared_by_id))
        shared = folder.search([("access_token", "=", access_token)], limit=1)
        if not shared.pan_link_upload:
            return None
        return Right(partner, self._pan_first_colleague(shared.pan_link_user_id))

    def _pan_may_add(self):
        """Whether this user may put a file in this folder. `permission_create` of a
        folder is about the folder itself: whether one may make it where it is."""
        self.ensure_one()
        if self.env.su:
            return True
        if self._pan_of_record():
            return self.has_access("read") and self.has_access("create")
        trashed = self.sudo().pan_trash_date
        return not trashed and bool(self._pan_upload_right_of_user())

    @api.depends_context("uid")
    def _compute_pan_may_add(self):
        for folder in self:
            real = folder._origin.sudo(False)
            folder.pan_may_add = bool(real) and real._pan_may_add()

    def _pan_upload_right_of_user(self):
        user = self.env.user
        if user._is_public() or not self.has_access("read"):
            return None
        if not (self._pan_adds_files() and self._pan_own("read")):
            opened = self._pan_folders_shared("create")
            if opened is None or not self.sudo().search_count(
                Domain("id", "=", self.id) & Domain("id", "in", opened)
            ):
                return None
        if not user.share:
            return Right(self.env["res.partner"], user.sudo())
        rows = self._pan_opened_by().pan_access_ids.filtered(
            lambda row: row.partner_id == user.partner_id and row.role == "edit"
        )
        return Right(
            user.partner_id.sudo(), self._pan_first_colleague(rows[:1].shared_by_id)
        )

    def _pan_first_colleague(self, *users):
        """The owner of what comes in: who shared it, else of the folder."""
        for user in (*users, self.sudo().pan_owner_id):
            if user.active and not user.share and not user._is_superuser():
                return user
        return self.env["res.users"].sudo()

    def _pan_take_upload(self, right, uploads):
        """Adds these files to this folder. (the files, [(name, why not)])"""
        folder = self.sudo()
        File = self.env["dms.file"].sudo()
        limit = File._get_binary_max_size() * 1024 * 1024
        uploads = [one for one in uploads if one.filename]
        left = [(one.filename, self.env._("too many files")) for one in uploads]
        room = min(FILES_AT_ONCE, self._pan_upload_room())
        left, uploads = left[room:], uploads[:room]
        vals_list = []
        for one in uploads:
            content = one.read(limit + 1) if limit > 0 else one.read()
            why = File._pan_not_taken(one.filename, len(content), content=content)
            if why:
                left.append((one.filename, why))
                continue
            vals_list.append(
                {
                    "name": one.filename,
                    "directory_id": self.id,
                    "content": base64.b64encode(content),
                    "pan_owner_id": right.owner.id,
                    "pan_partner_id": right.partner.id,
                    # As open as the folder: else who has the link does not
                    # see in there what they just added.
                    "pan_company_id": folder.pan_company_id.id,
                    "pan_by_link": True,
                }
            )
        added = File
        if vals_list:
            added = File.with_context(pan_free_names=True, pan_upload=True).create(
                vals_list
            )
            self._pan_count_uploads(len(added))
            added = added.with_context(pan_free_names=False, pan_upload=False)
            note = office(self.env)
            folder._message_log(
                body=note._(
                    "Added by %(who)s: %(files)s",
                    who=right.partner.display_name or note._("the link"),
                    files=", ".join(added.mapped("name")),
                )
            )
            folder._pan_arrived(added)
        return added, left

    def _pan_upload_room(self):
        """How many more files this folder takes today."""
        try:
            param = self.env["ir.config_parameter"].sudo().get_param(FILES_A_DAY)
            limit = int(param or 100)
        except ValueError:
            limit = 100
        return max(0, limit - self._pan_count_uploads(0))

    def _pan_count_uploads(self, number):
        """`number` more came in; gives how many there are in the day that began
        with the first. Counted in the row of the folder, which is held until the
        end: of two uploads at once the second starts again and sees the first.
        Counting the files does not do, this transaction does not see all."""
        self.ensure_one()
        self.sudo().flush_recordset()
        now = fields.Datetime.now()
        self.env.cr.execute(
            SQL(
                """
                UPDATE dms_directory SET
                    pan_uploads = CASE WHEN pan_uploads_since > %(since)s
                                  THEN coalesce(pan_uploads, 0) ELSE 0 END
                                  + %(number)s,
                    pan_uploads_since = CASE WHEN pan_uploads_since > %(since)s
                                        THEN pan_uploads_since ELSE %(now)s END
                WHERE id = %(id)s RETURNING pan_uploads
                """,
                number=number,
                now=now,
                since=now - timedelta(days=1),
                id=self.id,
            )
        )
        self.sudo().invalidate_recordset(["pan_uploads", "pan_uploads_since"])
        return self.env.cr.fetchone()[0]

    # -- what the folder does with it --------------------------------------

    def _pan_arrived(self, files):
        """The tags and the activity this folder has for what comes in. Of the
        nearest folder that has an address, for a folder a mail made."""
        folder = self.sudo()
        files = files.sudo()
        if folder.pan_arrival_tag_ids:
            files.write(
                {"tag_ids": [Command.link(t.id) for t in folder.pan_arrival_tag_ids]}
            )
        kind = folder.pan_arrival_activity_type_id
        if not kind:
            return
        today = fields.Date.context_today(folder)
        for one in files:
            for user in folder.pan_arrival_user_id | folder.pan_owner_id:
                if user.active and one.with_user(user).has_access("read"):
                    one.activity_schedule(
                        activity_type_id=kind.id,
                        user_id=user.id,
                        date_deadline=today + timedelta(days=folder.pan_arrival_days),
                    )
                    break

    def _process_message(self, msg_dict, extra_values=False):
        if self._pan_mail_refused(msg_dict):
            return super()._process_message(msg_dict, extra_values=extra_values)
        File = self.env["dms.file"].sudo().with_context(active_test=False)
        last = File.search([], order="id desc", limit=1).id or 0
        res = super()._process_message(msg_dict, extra_values=extra_values)
        address = self.sudo()
        while address and not address.alias_name:
            address = address.parent_id
        address = address or self.sudo()
        if address.pan_mail_body and not msg_dict["attachments"]:
            self._pan_keep_mail(msg_dict)
        added = File.search([("directory_id", "=", self.id), ("id", ">", last)])
        if added:
            author = self.env["res.partner"].browse(msg_dict.get("author_id") or [])
            if author and not self._pan_is_colleague(msg_dict):
                added.filtered(lambda f: not f.pan_partner_id).pan_partner_id = author
            address._pan_arrived(added)
        return res

    def _pan_keep_mail(self, msg_dict):
        """The text of a mail as a file."""
        words = office(self.env)
        subject = msg_dict.get("subject") or words._("Email")
        head = [
            (words._("From"), msg_dict.get("email_from")),
            (words._("Date"), msg_dict.get("date")),
            (words._("Subject"), subject),
        ]
        body = Markup("<p>%s</p>%s") % (
            Markup("<br>").join(
                Markup("<b>%s</b>: %s") % (name, value) for name, value in head if value
            ),
            html_sanitize(msg_dict.get("body") or "", sanitize_attributes=True),
        )
        page = (
            Markup('<!DOCTYPE html><html><head><meta charset="utf-8"></head>')
            + Markup("<body>%s</body></html>") % body
        )
        content = str(page).encode()
        File = self.env["dms.file"].sudo()
        name = f"{subject[:120]}.html"
        why = File._pan_not_taken(name, len(content), content=content)
        if why:
            File._pan_log_left_out(self, [(name, why)])
            return
        File.with_context(pan_free_names=True).create(
            {
                "name": name,
                "directory_id": self.id,
                "content": base64.b64encode(content),
            }
        )


class DmsSecurityMixin(models.AbstractModel):
    _inherit = "dms.security.mixin"

    def _pan_visited(self, access_token=None):
        """Somebody it is shared with came by, in the portal or by the link."""
        Access = self.env["pan.documents.access"].sudo()
        if access_token:
            return Access._pan_of_token(access_token)._pan_seen()
        one, rows = self.sudo(), Access
        if not one._pan_of_record():
            rows = one.pan_access_ids | one._pan_opened_by().pan_access_ids
        mine = self.env.user.partner_id
        rows.filtered(lambda row: row.partner_id == mine)._pan_seen()


class DmsFile(models.Model):
    _inherit = "dms.file"

    pan_by_link = fields.Boolean(
        string="Added from Outside",
        copy=False,
        readonly=True,
        help="Somebody added it in the portal or by a link.",
    )

    @api.model
    def _pan_follows(self, name):
        return name == "pan_by_link" or super()._pan_follows(name)
