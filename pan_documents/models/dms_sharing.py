# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""What a share opens: with one person, with every colleague, or by link.

It comes on top of what access groups give and is never wider than what the one
who shares has. The share of a folder opens what is in it, down to a folder
with groups of its own. *Only for* and the company of a file or folder stay in
force. A file or folder in the folder of a record is not shared: that follows
the record.

Two layers, and the difference matters:

- `_get_domain_by_access_groups`: what the share of a folder opens, and what is
  open to every colleague. *Only for* and the company narrow it afterwards.
- `_get_permission_domain` of a file: a file that is shared itself. That names
  the file, so *Only for*, which says who of the folder, does not close it.

What somebody has only because it was shared with them in person cannot be
passed on: it would outlive the end date (`_pan_own`).
"""

import hashlib

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain
from odoo.http import request
from odoo.tools import SQL

from . import dms_directory, dms_file
from .languages import office
from .pan_documents_access import ROLES

# What each role may do. Nobody deletes by a share.
ROLES_FOR = {"read": ("view", "edit"), "create": ("edit",), "write": ("edit",)}
# Said with Share, and by no other way.
SHARE_FIELDS = {
    "pan_access_ids",
    "pan_internal_access",
    "pan_link_password",
    "pan_link_tried_at",
    "pan_link_tries",
}
LINK_ENDED = {
    "access_token": False,
    "pan_link_until": False,
    "pan_link_password": False,
    "pan_link_tries": 0,
}
# Who opens it follows from these: not for somebody it was only shared with.
PLACE = {"directory_id", "parent_id", "pan_access_group_ids", "pan_owner_id"}
PLACE |= {"pan_link_until", "pan_company_id", "active"}
# Among the ids of people.
EVERY_COLLEAGUE = -1
TRIES, TRIES_MINUTES = 10, 15
SESSION_KEY = "pan_documents_links"


class DmsSecurityMixin(models.AbstractModel):
    _inherit = "dms.security.mixin"

    # The field of pan.documents.access that points here.
    _pan_share_field = None

    pan_internal_access = fields.Selection(
        ROLES,
        string="Internal Users",
        copy=False,
        help="What every colleague may do here, on top of the access groups.",
    )
    pan_link_password = fields.Char(
        "Link Password", copy=False, groups=fields.NO_ACCESS
    )
    pan_link_tries = fields.Integer(
        "Password Tries", copy=False, groups=fields.NO_ACCESS
    )
    pan_link_tried_at = fields.Datetime(
        "Last Password Try", copy=False, groups=fields.NO_ACCESS
    )
    pan_has_link = fields.Boolean(
        string="Shared by Link", compute="_compute_pan_has_link", compute_sudo=True
    )
    pan_may_share = fields.Boolean("May Share", compute="_compute_pan_may_share")
    pan_shared_with_me = fields.Boolean(
        string="Shared with Me",
        compute="_compute_pan_shared_with_me",
        search="_search_pan_shared_with_me",
    )

    def _compute_pan_has_link(self):
        for one in self:
            one.pan_has_link = bool(one.access_token)

    @api.depends_context("uid")
    def _compute_pan_may_share(self):
        for one in self:
            one.pan_may_share = bool(one.id) and not one._pan_share_problem("view")

    @api.depends_context("uid")
    def _compute_pan_shared_with_me(self):
        mine = self._pan_mine()[self._pan_share_field].sudo(self.env.su)
        for one in self:
            one.pan_shared_with_me = one in mine

    @api.model
    def _search_pan_shared_with_me(self, operator, value):
        """What a colleague shared with the user in person, by name: not what is
        in it. Whether they can open it is asked as always."""
        if operator != "in":
            return NotImplemented
        return Domain("id", "in", self._pan_mine()[self._pan_share_field].ids)

    @api.model
    def _pan_mine(self):
        """What is shared with the user in person, and runs."""
        rows = self.env["pan.documents.access"].sudo()
        return rows.search(
            Domain("partner_id", "=", self.env.user.partner_id.id)
            & Domain(self._pan_share_field, "!=", False)
            & rows._pan_running()
        )

    # -- what is open ------------------------------------------------------

    @api.model
    def _pan_shares_count(self):
        """Whether what was shared with the user in person counts here. The
        visitor who did not log in is nobody in person."""
        user = self.env.user
        return not self.env.context.get("pan_without_shares") and not user._is_public()

    @api.model
    def _pan_folders_sql(self, seeds):
        """The ids of these folders and of those below them that have no groups
        of their own. Not in the storages where access follows a record."""
        self.env["dms.directory"].flush_model(
            ["inherit_group_ids", "pan_internal_access", "parent_id", "storage_id"]
        )
        self.env["dms.storage"].flush_model(
            ["inherit_access_from_parent_record", "pan_role"]
        )
        return SQL(
            """(
            WITH RECURSIVE opened(id) AS (
                SELECT d.id FROM dms_directory d
                  JOIN dms_storage s ON s.id = d.storage_id
                 WHERE d.id IN (%s)
                   AND NOT coalesce(s.inherit_access_from_parent_record, false)
                   AND s.pan_role IS DISTINCT FROM 'records'
                UNION
                SELECT c.id FROM dms_directory c JOIN opened o ON c.parent_id = o.id
                 WHERE c.inherit_group_ids
            ) SELECT id FROM opened)""",
            seeds,
        )

    @api.model
    def _pan_folders_for_colleagues(self, operation):
        """The folders every colleague may do this in, or None."""
        if operation not in ROLES_FOR or not self.env.user._is_internal():
            return None
        return self._pan_folders_sql(
            SQL(
                "SELECT id FROM dms_directory WHERE pan_internal_access IN %s",
                ROLES_FOR[operation],
            )
        )

    @api.model
    def _pan_rows_sql(self, field, operation):
        """What is shared with the user in person and runs."""
        Access = self.env["pan.documents.access"].sudo()
        Access.flush_model()
        return SQL(
            "SELECT %s FROM pan_documents_access WHERE partner_id = %s "
            "AND role IN %s AND %s IS NOT NULL AND %s",
            SQL.identifier(field),
            self.env.user.partner_id.id,
            ROLES_FOR[operation],
            SQL.identifier(field),
            Access._pan_running_sql(),
        )

    @api.model
    def _pan_folders_shared(self, operation):
        """The folders the user may do this in by a share in person, or None."""
        if operation not in ROLES_FOR or not self._pan_shares_count():
            return None
        return self._pan_folders_sql(self._pan_rows_sql("directory_id", operation))

    def _pan_own(self, operation):
        """Those of these the user may do this with, apart from what was shared
        with them in person."""
        if self.env.su or not self:
            return self
        model = self.with_context(pan_without_shares=True).browse()
        domain = Domain(model._get_permission_domain("in", [True], operation))
        everything = self.sudo().with_context(active_test=False)
        found = set(everything.search(Domain("id", "in", self.ids) & domain).ids)
        return self.filtered(lambda one: one.id in found)

    # -- who shares --------------------------------------------------------

    def _pan_of_record(self):
        """Whether its access follows a record, and is not shared."""
        storage = self.sudo().storage_id
        return storage.pan_role == "records" or (
            storage.inherit_access_from_parent_record
        )

    def _pan_adds_files(self):
        """Whether the user may put files here, apart from a share in person."""
        return True

    def _pan_share_problem(self, role):
        """Why the user cannot give this role here, or None.

        Who may: the owner, whoever may change it, and a manager of Documents.
        What they give: what they have themselves.
        """
        self.ensure_one()
        if self._pan_of_record():
            return self.env["dms.directory"]._pan_no_link()
        if self.env.su:
            return None
        may_read = self.env.user.has_group("dms.group_dms_user")
        may_read = may_read and self.has_access("read") and self._pan_own("read")
        writes = may_read and self._pan_own("write")
        owner = may_read and self.sudo().pan_owner_id == self.env.user
        if not (writes or owner or (may_read and self._pan_decides_access())):
            return self.env._(
                "Only the owner, whoever may change it and a manager of Documents "
                "can share this."
            )
        if role == "edit" and not (writes and self._pan_adds_files()):
            return self.env._("You can only view this, so you cannot give more.")
        return None

    def _pan_check_share(self, role):
        for one in self:
            problem = one._pan_share_problem(role)
            if problem:
                raise AccessError(problem)

    def _pan_check_share_with(self, partner, role):
        """Somebody who could not open it is told to who shares, not to them."""
        self.ensure_one()
        users = partner.sudo().with_context(active_test=False).user_ids
        if any(user._is_public() or user._is_superuser() for user in users):
            raise UserError(self.env._("Choose a person."))
        users = users.filtered("active")
        one = self.sudo()
        if (
            role == "edit"
            and self._name == "dms.file"
            and not any(user.has_group("dms.group_dms_user") for user in users)
        ):
            raise UserError(
                self.env._(
                    "%s does not use Documents, so can only view a file.",
                    partner.display_name,
                )
            )
        for company in one.pan_company_id | one.storage_id.company_id:
            if users and not any(company in user.company_ids for user in users):
                raise UserError(
                    self.env._(
                        "%(person)s does not work in %(company)s, the company this "
                        "is for.",
                        person=partner.display_name,
                        company=company.name,
                    )
                )

    def _pan_share_with(self, partners, role, until=False, notify=True, message=None):
        """Share this with these contacts. Without a login the mail is the only
        way in, so then there is always one."""
        self.ensure_one()
        rows = self.env["pan.documents.access"]
        for partner in partners:
            rows |= rows._pan_give(self, partner, role, until)
        rows.filtered(
            lambda row: notify or not row.sudo().partner_id.user_ids
        )._pan_mail(message)
        return rows

    @api.model
    def _pan_check_link_until(self, until):
        """A link runs up to and including its last day."""
        today = fields.Date.context_today(self)
        if not self.env.su and until and fields.Date.to_date(until) < today:
            raise UserError(self.env._("The end date is in the past."))

    def _pan_set_general(
        self, internal=None, link=None, upload=None, until=None, password=None
    ):
        """What every colleague may do, and what the link opens. None: as it is.

        internal: "view", "edit" or False. link: True or False. password: a text,
        or False for none.
        """
        self.ensure_one()
        self._pan_check_share("edit" if internal == "edit" or upload else "view")
        if until:
            self._pan_check_link_until(until)
        one, vals = self.sudo(), {}
        if internal is not None:
            vals["pan_internal_access"] = internal
        if link is False:
            one._pan_end_link()
        elif link or one.access_token:
            if not one.access_token:
                one._pan_end_link()  # nothing of the one before it
                one._portal_ensure_token()
            if until is not None:
                vals["pan_link_until"] = until
            if password is not None:
                crypt = self.env["res.users"]._crypt_context()
                vals["pan_link_password"] = password and crypt.hash(password)
                vals["pan_link_tries"] = 0
            if upload is not None and "pan_link_upload" in self._fields:
                vals["pan_link_upload"] = upload
                vals["pan_link_user_id"] = upload and self.env.uid
        if vals:
            one.write(vals)

    def action_pan_share(self):
        self.ensure_one()
        self._pan_check_share("view")
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "pan_documents.action_share_dms_file"
        )
        action["name"] = self.env._("Share: %s", self.name)
        action["context"] = {"active_model": self._name, "active_id": self.id}
        return action

    # -- the link ----------------------------------------------------------

    @api.model
    def _pan_link_values_ended(self):
        return dict(LINK_ENDED)

    def _pan_end_link(self):
        self.sudo().write(self._pan_link_values_ended())

    def _pan_is_shared(self):
        one = self.sudo()
        return bool(one.access_token or one.pan_access_ids or one.pan_internal_access)

    def _pan_stands_alone(self):
        """A folder that is more than its files: it cannot be emptied into
        another one, nor another one into it, without a change for somebody."""
        one = self.sudo()
        return bool(
            one._pan_is_shared()
            or one.group_ids
            or one.activity_ids
            or one.alias_name
            or one.pan_owner_id
            or one.pan_arrival_activity_type_id
        )

    @api.model
    def _pan_shared_domain(self):
        return (
            Domain("access_token", "!=", False)
            | Domain("pan_access_ids", "!=", False)
            | Domain("pan_internal_access", "!=", False)
        )

    def _pan_end_sharing(self):
        """What was shared closed for somebody since: all of it ends."""
        one, words = self.sudo(), office(self.env)
        text = words._("Link ended: access changed.")
        if one.pan_access_ids or one.pan_internal_access:
            text = words._("Sharing ended: access changed.")
        one.pan_access_ids.unlink()
        one.write(dict(self._pan_link_values_ended(), pan_internal_access=False))
        one._message_log(body=text)

    def _pan_audience(self):
        """Every colleague counts as one more person, where a folder above is
        open to them. Not what is said on this one itself: that ends with it."""
        people, companies, of_record = super()._pan_audience()
        above = self.sudo()._pan_opened_by()
        if above._name == self._name:
            above -= self.sudo()
        if any(above.mapped("pan_internal_access")):
            people = people | {EVERY_COLLEAGUE}
        return people, companies, of_record

    def _pan_link_key(self):
        """What a visitor who gave the password keeps in the session. Another
        link or another password asks again."""
        one = self.sudo()
        text = f"{one._name},{one.id},{one.access_token},{one.pan_link_password}"
        return hashlib.sha256(text.encode()).hexdigest()

    def _pan_link_locked(self):
        """Whether the link still asks this visitor for the password."""
        self.ensure_one()
        if not self.sudo().pan_link_password:
            return False
        return not request or (
            self._pan_link_key() not in request.session.get(SESSION_KEY, [])
        )

    def _pan_link_answers(self):
        """Whether the link of this one opens it now, for this visitor."""
        return self._pan_link_runs() and not self._pan_link_locked()

    def _pan_try_password(self, password):
        """Opens the link for this visitor. A number of tries for everybody
        together, so another browser gives no new ones."""
        self.ensure_one()
        one = self.sudo()
        one.flush_recordset()
        self.env.cr.execute(
            SQL(
                """
                UPDATE %(table)s SET
                    pan_link_tries = CASE WHEN pan_link_tried_at > %(since)s
                                     THEN coalesce(pan_link_tries, 0) + 1 ELSE 1 END,
                    pan_link_tried_at = CASE WHEN pan_link_tried_at > %(since)s
                                        THEN pan_link_tried_at ELSE %(now)s END
                WHERE id = %(id)s RETURNING pan_link_tries
                """,
                table=SQL.identifier(self._table),
                now=fields.Datetime.now(),
                since=fields.Datetime.subtract(
                    fields.Datetime.now(), minutes=TRIES_MINUTES
                ),
                id=self.id,
            )
        )
        tries = self.env.cr.fetchone()[0]
        one.invalidate_recordset(["pan_link_tries", "pan_link_tried_at"])
        if tries > TRIES or not one.pan_link_password:
            return False
        crypt = self.env["res.users"]._crypt_context()
        if not crypt.verify((password or "")[:200], one.pan_link_password):
            return False
        one.pan_link_tries = 0
        given = request.session.get(SESSION_KEY, [])
        request.session[SESSION_KEY] = [*given[-20:], self._pan_link_key()]
        return True

    # -- changes -----------------------------------------------------------

    @api.model
    def _pan_check_may_add(self):
        """dms makes a record as superuser and then asks whether the folder is
        open for it. A customer who may add files there does that in the portal,
        with its limits."""
        if not self.env.su and self.env.user.share:
            self.env["ir.model.access"].check(self._name, "create")

    def _pan_check_place(self, vals):
        """Somebody it was shared with may change it, not where it is or who else
        opens it: they would give more than they have."""
        names = PLACE & set(vals) & set(self._fields)
        if self.env.su or not names:
            return
        for one in self - self._pan_own("write"):
            for name in names:
                field = self._fields[name]
                now = field.convert_to_write(one.sudo()[name], one.sudo())
                if not self._pan_same(name, vals[name], now):
                    raise AccessError(
                        self.env._(
                            "%s was shared with you. Where it is and who opens it is "
                            "up to its owner.",
                            one.sudo().name,
                        )
                    )


class PanDocumentsShared(models.AbstractModel):
    """Before what `portal` and `mail` have: they come ahead of dms.security.mixin
    in a file or folder, so nothing in there changes them."""

    _name = "pan.documents.shared"
    _description = "Documents Pro: the link and the chatter of what is shared"

    def _portal_ensure_token(self):
        """The token is for managers to read: it goes on after a share ends."""
        return super(PanDocumentsShared, self.sudo())._portal_ensure_token()

    def _sign_token(self, pid):
        return super(PanDocumentsShared, self.sudo())._sign_token(pid)

    def _get_share_url(
        self, redirect=False, signup_partner=False, pid=None, share_token=True
    ):
        """The link of everybody is for who may share it."""
        if self._pan_share_problem("view"):
            share_token, pid = False, None
        if share_token:
            self.check_access("read")
        return super(PanDocumentsShared, self.sudo())._get_share_url(
            redirect=redirect,
            signup_partner=signup_partner,
            pid=pid,
            share_token=share_token,
        )

    def get_portal_url(self, *args, **kwargs):
        """This makes a link, or tells the one there is: for who may share it.
        Everyone can ask for it, also outside the screens."""
        self.ensure_one()
        self.check_access("read")
        if self - self._pan_own("read"):
            raise AccessError(
                self.env._("This was shared with you: you cannot share it further.")
            )
        self._pan_check_share("view")
        return super().get_portal_url(*args, **kwargs)

    # -- the chatter -------------------------------------------------------

    def _mail_get_operation_for_mail_message_operation(self, message_operation):
        """A customer reads the file that was shared with them, not what
        colleagues say about it."""
        res = super()._mail_get_operation_for_mail_message_operation(message_operation)
        if self.env.user.share:
            asked = self.sudo(False)
            own = set(asked._pan_own("read").ids)
            res = {one: res[one] if one.id in own else None for one in res}
        return res

    @api.model
    def _get_thread_with_access(self, thread_id, **kwargs):
        thread = super()._get_thread_with_access(thread_id, **kwargs)
        if thread and self.env.user.share and not thread.sudo(False)._pan_own("read"):
            return self.browse()
        return thread


class DmsDirectory(models.Model):
    _name = "dms.directory"
    _inherit = ["pan.documents.shared", "dms.directory"]

    _pan_share_field = "directory_id"
    _pan_follow_fields = (
        dms_directory.DmsDirectory._pan_follow_fields
        | SHARE_FIELDS
        | {"pan_link_upload", "pan_link_user_id"}
    )

    access_token = fields.Char(groups="dms.group_dms_manager")
    pan_access_ids = fields.One2many(
        "pan.documents.access",
        "directory_id",
        string="People",
        copy=False,
        groups="dms.group_dms_user",
    )
    pan_link_upload = fields.Boolean(
        string="Upload by Link",
        copy=False,
        help="Whoever has the link can add files here.",
    )
    pan_link_user_id = fields.Many2one(
        "res.users",
        string="Link by",
        copy=False,
        ondelete="set null",
        help="The owner of the files that come in by the link.",
    )

    @api.model
    def _get_domain_by_access_groups(self, operation):
        domain = Domain(super()._get_domain_by_access_groups(operation))
        # A new folder is made in one that is open.
        field = "parent_id" if operation == "create" else "id"
        for folders in (
            self._pan_folders_for_colleagues(operation),
            self._pan_folders_shared(operation),
        ):
            if folders is not None:
                domain |= Domain(field, "in", folders)
        return domain

    def _pan_adds_files(self):
        by_group = Domain("id", "in", self._get_access_groups_query("create"))
        folders = self._pan_folders_for_colleagues("create")
        if folders is not None:
            by_group |= Domain("id", "in", folders)
        return bool(self.sudo().search_count(Domain("id", "=", self.id) & by_group))

    def _pan_opened_by(self):
        """This folder and those above it whose share opens it too."""
        folder = self.sudo()
        found = folder.browse()
        while folder and folder not in found and not folder._pan_of_record():
            found |= folder
            folder = folder.inherit_group_ids and folder.parent_id
        return found

    def _pan_people(self):
        """With whom it is open by a share, so a move gives nobody more."""
        people = super()._pan_people()
        opened = self._pan_opened_by()
        for operation, roles in ROLES_FOR.items():
            if any(folder.pan_internal_access in roles for folder in opened):
                people[operation].add(EVERY_COLLEAGUE)
            shares = opened.pan_access_ids.filtered(
                lambda r, roles=roles: r.role in roles
            )
            people[operation] |= {("share", row.partner_id.id) for row in shares}
        return people

    def _pan_set_general(self, internal=None, **kwargs):
        """Who opens a folder is up to a manager of Documents. One person at a
        time is what others share."""
        now = self.sudo().pan_internal_access
        if internal is not None and (internal or False) != (now or False):
            if not self._pan_decides_access():
                self._pan_refuse_access()
        return super()._pan_set_general(internal=internal, **kwargs)

    @api.model
    def _pan_of_link(self, access_token):
        """Also the folder of a personal link."""
        folder = super()._pan_of_link(access_token)
        return (
            folder
            or self.env["pan.documents.access"]._pan_of_token(access_token).directory_id
        )

    @api.model_create_multi
    def create(self, vals_list):
        self._pan_check_may_add()
        return super().create(vals_list)

    @api.model
    def _pan_link_values_ended(self):
        return dict(
            super()._pan_link_values_ended(),
            pan_link_upload=False,
            pan_link_user_id=False,
        )

    def write(self, vals):
        self._pan_check_place(vals)
        self._pan_check_link_until(vals.get("pan_link_until"))
        return super().write(vals)

    def _get_parent_categories(self, access_token):
        """The folders above, as far as this visitor can open them."""
        path, folder = self.browse(), self
        row = self.env["pan.documents.access"]._pan_of_token(access_token)
        user_env = self.sudo(False).env
        while folder and folder not in path:
            opens = (
                folder.check_access_token(access_token)
                if access_token
                else folder.with_env(user_env).has_access("read")
            )
            if not opens and folder != self:
                break
            path = folder | path
            if row.directory_id == folder:
                break
            folder = folder.parent_id
        return path


class DmsFile(models.Model):
    _name = "dms.file"
    _inherit = ["pan.documents.shared", "dms.file"]

    _pan_share_field = "file_id"
    _pan_follow_fields = dms_file.DmsFile._pan_follow_fields | SHARE_FIELDS

    access_token = fields.Char(groups="dms.group_dms_manager")
    pan_access_ids = fields.One2many(
        "pan.documents.access",
        "file_id",
        string="People",
        copy=False,
        groups="dms.group_dms_user",
    )

    @api.model
    def _get_domain_by_access_groups(self, operation):
        domain = Domain(super()._get_domain_by_access_groups(operation))
        folders = self._pan_folders_for_colleagues(operation)
        if folders is not None:
            domain |= Domain("directory_id", "in", folders) & Domain(
                "pan_of_model", "=", False
            )
            domain |= self._pan_domain_colleagues(operation)
        folders = self._pan_folders_shared(operation)
        if folders is not None:
            # An archived one is closed for who only has it by a share.
            domain |= (
                Domain("directory_id", "in", folders)
                & Domain("active", "=", True)
                & Domain("pan_of_model", "=", False)
            )
        return domain

    @api.model
    def _pan_domain_colleagues(self, operation):
        """The files that are open to every colleague themselves."""
        if operation not in ("read", "write") or not self.env.user._is_internal():
            return Domain.FALSE
        return (
            Domain("pan_internal_access", "in", ROLES_FOR[operation])
            & self._pan_domain_not_of_record()
        )

    @api.model
    def _pan_domain_not_of_record(self):
        """A share never opens what follows a record: a file in the folder of one,
        or the file of a bill."""
        return Domain("pan_of_model", "=", False) & Domain(
            "directory_id.storage_id_inherit_access_from_parent_record", "!=", True
        )

    @api.model
    def _pan_domain_shared(self, operation):
        """The files that are shared with the user themselves."""
        if operation not in ("read", "write") or not self._pan_shares_count():
            return Domain.FALSE
        return (
            Domain("id", "in", SQL("(%s)", self._pan_rows_sql("file_id", operation)))
            & Domain("active", "=", True)
            & Domain("pan_company_id", "in", [False, *self.env.companies.ids])
            & self._pan_domain_not_of_record()
        )

    @api.model
    def _get_permission_domain(self, operator, value, operation):
        domain = Domain(super()._get_permission_domain("in", [True], operation))
        asked = self.sudo(False)
        if not asked.env.su:
            domain |= asked._pan_domain_shared(operation)
        return domain if operator == "in" else ~domain

    def check_access(self, operation):
        """dms asks for access to the folder as well. One that is shared itself is
        open without."""
        if self.env.su or not self or operation not in ("read", "write"):
            return super().check_access(operation)
        named = self._pan_domain_shared(operation) | self._pan_domain_colleagues(
            operation
        )
        found = (
            self.sudo()
            .with_context(active_test=False)
            .search(Domain("id", "in", self.ids) & named)
        )
        direct = self.filtered(lambda f: f.id in found._ids)
        if direct and (refused := direct._check_access(operation)):
            raise refused[1]()
        return super(DmsFile, self - direct).check_access(operation)

    def write(self, vals):
        self._pan_check_place(vals)
        self._pan_check_link_until(vals.get("pan_link_until"))
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        self._pan_check_may_add()
        return super().create(vals_list)

    def _pan_opened_by(self):
        return self.sudo().directory_id._pan_opened_by()

    def _pan_of_record(self):
        return super()._pan_of_record() or bool(self.sudo().pan_of_model)

    def check_access_token(self, access_token=False):
        if super().check_access_token(access_token):
            return True
        row = self.env["pan.documents.access"]._pan_of_token(access_token)
        dms_file = self.sudo()
        return bool(
            row.file_id
            and row.file_id == dms_file
            and dms_file.active
            and not dms_file._pan_of_record()
        )
