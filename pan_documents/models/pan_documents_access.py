# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""A file or folder that is shared with one person.

A row says who (a contact, with or without a login), as what (viewer or editor)
and until when. It is read when somebody opens something, so a row that ended
closes by itself. See `dms_sharing` for what a row opens.
"""

import uuid

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain
from odoo.tools import SQL, email_normalize

ROLES = [("view", "Viewer"), ("edit", "Editor")]
GIVEN = {"directory_id", "file_id", "partner_id", "role", "expiration_date"}


class PanDocumentsAccess(models.Model):
    _name = "pan.documents.access"
    _description = "Access to a File or Folder"
    _rec_name = "partner_id"
    _order = "id"

    directory_id = fields.Many2one(
        "dms.directory", string="Folder", ondelete="cascade", index=True, readonly=True
    )
    file_id = fields.Many2one(
        "dms.file", string="File", ondelete="cascade", index=True, readonly=True
    )
    partner_id = fields.Many2one(
        "res.partner",
        string="Person",
        required=True,
        ondelete="cascade",
        index=True,
        readonly=True,
    )
    role = fields.Selection(ROLES, required=True, default="view")
    expiration_date = fields.Datetime(string="Ends on")
    last_access_date = fields.Datetime(
        string="Last Visit",
        readonly=True,
        help="When this person last came by the portal or the link in the mail.",
    )
    shared_by_id = fields.Many2one(
        "res.users", string="Shared by", readonly=True, ondelete="set null"
    )
    # The link in the mail of somebody without a login. Of nobody else.
    access_token = fields.Char(groups=fields.NO_ACCESS, copy=False, index=True)

    _one_target = models.Constraint(
        "CHECK (num_nonnulls(directory_id, file_id) = 1)",
        "Access is to one file or to one folder.",
    )
    _folder_once = models.Constraint(
        "UNIQUE (directory_id, partner_id)", "This person has access already."
    )
    _file_once = models.Constraint(
        "UNIQUE (file_id, partner_id)", "This person has access already."
    )

    def _pan_target(self):
        self.ensure_one()
        return self.directory_id or self.file_id

    @api.model
    def _pan_running(self):
        now = fields.Datetime.now()
        return Domain("expiration_date", "=", False) | Domain(
            "expiration_date", ">", now
        )

    @api.model
    def _pan_running_sql(self):
        return SQL(
            "(expiration_date IS NULL OR expiration_date > %s)", fields.Datetime.now()
        )

    # -- who gives it ------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        """Who opens something is said by who may share it. Everything is filled
        in here: a default, which everyone can set for themselves, says nothing."""
        out = []
        for vals in vals_list:
            if not self.env.su:
                if set(vals) - GIVEN:
                    raise AccessError(
                        self.env._("Give a person, a role and an end date.")
                    )
                vals = {name: vals.get(name) or False for name in GIVEN}
                vals["role"] = vals["role"] or "view"
                vals["shared_by_id"] = self.env.uid
                vals["last_access_date"] = False
                target = self.env["dms.directory"].browse(vals["directory_id"] or [])
                target = target or self.env["dms.file"].browse(vals["file_id"] or [])
                if not target:
                    raise UserError(self.env._("Choose what to share."))
                partner = self.env["res.partner"].browse(vals["partner_id"] or [])
                partner.check_access("read")
                self._pan_check_until(vals["expiration_date"])
                target._pan_check_share(vals["role"])
                if partner == self.env.user.partner_id:
                    raise UserError(self.env._("You have access already."))
                target._pan_check_share_with(partner, vals["role"])
            out.append(dict(vals, access_token=str(uuid.uuid4())))
        rows = super(PanDocumentsAccess, self.sudo()).create(out)
        rows.flush_recordset()
        return rows.sudo(self.env.su)

    def write(self, vals):
        if self.env.su:
            return super().write(vals)
        if set(vals) - {"role", "expiration_date"}:
            raise AccessError(
                self.env._("Only the role and the end date can be changed.")
            )
        self._pan_check_until(vals.get("expiration_date"))
        for row in self:
            target = row._pan_target()
            role = vals.get("role") or row.role
            target._pan_check_share(role)
            target._pan_check_share_with(row.sudo().partner_id, role)
        return super(PanDocumentsAccess, self.sudo()).write(vals)

    def unlink(self):
        if not self.env.su:
            for row in self:
                row._pan_target()._pan_check_share("view")
        return super(PanDocumentsAccess, self.sudo()).unlink()

    @api.model
    def _pan_check_until(self, until):
        if until and fields.Datetime.to_datetime(until) <= fields.Datetime.now():
            raise UserError(self.env._("The end date is in the past."))

    @api.model
    def _pan_give(self, target, partner, role, until=False):
        """Share with somebody, or change what they have. Gives the row."""
        field = target._pan_share_field
        row = self.search(
            [(field, "=", target.id), ("partner_id", "=", partner.id)], limit=1
        )
        vals = {"role": role, "expiration_date": until}
        if row:
            row.write(vals)
            return row
        return self.create(dict(vals, partner_id=partner.id, **{field: target.id}))

    def action_pan_remove(self):
        target = self._pan_target()
        self.unlink()
        return target.action_pan_share()

    def action_pan_send(self):
        self._pan_target()._pan_check_share(self.role)
        self._pan_mail()
        return self._pan_target().action_pan_share()

    # -- the way in --------------------------------------------------------

    @api.model
    def _pan_of_token(self, token):
        """The row this is the personal link of, while it runs."""
        if not token or not isinstance(token, str) or "\0" in token:
            return self.sudo().browse()
        return self.sudo().search(
            Domain("access_token", "=", token) & self._pan_running(), limit=1
        )

    def _pan_url(self):
        """Where this person opens it. Somebody who can log in does that; the
        personal link is for who cannot."""
        self.ensure_one()
        row = self.sudo()
        target = row._pan_target()
        users = row.partner_id.user_ids
        if any(user.has_group("dms.group_dms_user") for user in users):
            url = f"/mail/view?model={target._name}&res_id={target.id}"
        elif users:
            url = target.access_url
        else:
            url = f"{target.access_url}?access_token={row.access_token}"
        return target.get_base_url() + url

    def _pan_mail(self, message=None):
        """The mail that says so, in the language of its reader. It is about no
        record: the personal link is for its reader alone."""
        template = self.env.ref("pan_documents.mail_template_shared").sudo()
        for row in self.sudo():
            if not email_normalize(row.partner_id.email or ""):
                raise UserError(
                    self.env._("%s has no email address.", row.partner_id.display_name)
                )
            target = row._pan_target()
            template.with_context(
                pan_link=row._pan_url(),
                pan_name=target.name,
                pan_message=message,
                pan_sender=self.env.user.name,
            ).send_mail(
                row.id,
                email_layout_xmlid="mail.mail_notification_light",
                email_values={
                    "email_from": self.env.user.email_formatted
                    or self.env.company.email_formatted,
                    "author_id": self.env.user.partner_id.id,
                    "model": False,
                    "res_id": False,
                },
            )

    def _pan_seen(self):
        """This person came by. Not kept up to the minute, and never waited for."""
        if not self.ids:
            return
        self.env.cr.execute(
            """
            UPDATE pan_documents_access SET last_access_date = %(now)s
            WHERE id IN (SELECT id FROM pan_documents_access WHERE id = ANY(%(ids)s)
                AND (last_access_date IS NULL
                     OR last_access_date < %(now)s - interval '10 minutes')
                FOR UPDATE SKIP LOCKED)
            """,
            {"now": fields.Datetime.now(), "ids": self.ids},
        )
        self.invalidate_recordset(["last_access_date"], flush=False)

    # -- merged contacts ---------------------------------------------------

    @api.model
    def _pan_merge(self, sources, target):
        """One row is left where two contacts that become one both had access: the
        one that lasts longest, and of those the higher role. Never more than one
        of them had."""
        rows = self.sudo().search([("partner_id", "in", (sources | target).ids)])
        rows.flush_recordset()
        for same in rows.grouped(lambda r: (r.directory_id, r.file_id)).values():
            best = same.sorted(
                lambda r: (
                    not r.expiration_date,
                    r.expiration_date or fields.Datetime.now(),
                    r.role == "edit",
                    r.partner_id == target,
                )
            )[-1:]
            (same - best).unlink()
        self.env.flush_all()
