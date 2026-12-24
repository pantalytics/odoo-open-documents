# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""A portal user gets nothing from the record folders by inheritance.

dms lets anyone who can read a record read its folder and every file in it.
A portal user can read their own company and their own orders, so the
portal's /my/dms listed those folders, internal notes' attachments
included, which the chatter never shows them. Internal users keep the
inherited access; a folder shared on purpose goes by access token, which
does not pass through here.
"""

from contextlib import contextmanager

from odoo import Command, api, fields, models
from odoo.exceptions import AccessError
from odoo.fields import Domain
from odoo.tools import format_date

from .languages import office
from .pan_documents_fields import DEFAULTS_CHECKED, X2MANY

# Made together with a new folder, such as the files of a folder that is copied.
MADE_ALONG = {"child_directory_ids", "file_ids"}


class DmsSecurityMixin(models.AbstractModel):
    _name = "dms.security.mixin"
    _inherit = ["dms.security.mixin", "pan.documents.fields"]

    pan_company_id = fields.Many2one(
        "res.company",
        string="For company",
        index=True,
        default=lambda self: self._pan_working_company(),
        help="Only people of this company can open it. Empty: people of every company.",
    )

    pan_link_until = fields.Date(
        string="Link ends on",
        copy=False,
        help="The last day the link opens this. Empty: until you stop sharing.",
    )

    # -- links -------------------------------------------------------------

    def _pan_link_runs(self):
        """Whether the link of this one opens it today."""
        self.ensure_one()
        until = self.sudo().pan_link_until
        return not until or until >= fields.Date.context_today(self)

    def action_pan_stop_sharing(self):
        """The link stops working. Sharing again makes another one."""
        self.write({"access_token": False, "pan_link_until": False})

    def _pan_audience(self):
        """(ids of the people who can open it, companies it is for, whether its
        access follows a record)"""
        self.ensure_one()
        one = self.sudo()
        folder = one if one._name == "dms.directory" else one[one._directory_field]
        people = set(folder.complete_group_ids.users.ids)
        storage = folder.storage_id
        companies = set((one.pan_company_id | storage.company_id).ids)
        if self._pan_one_company():
            companies = set()
        return people, companies, storage.inherit_access_from_parent_record

    @api.model
    def _pan_closed_further(self, before, after):
        return bool(
            before[0] - after[0] or after[1] - before[1] or (after[2] and not before[2])
        )

    def _pan_with_link(self):
        """What has a link here: these, and for a folder all that is in it."""
        return [self.sudo().filtered("access_token")]

    @contextmanager
    def _pan_ends_links(self, changes=True):
        """A link ends when its file or folder closes for someone meanwhile."""
        shared = self._pan_with_link() if changes else []
        before = {one: one._pan_audience() for records in shared for one in records}
        yield
        for one, audience in before.items():
            if one.exists().access_token and self._pan_closed_further(
                audience, one._pan_audience()
            ):
                one.write({"access_token": False, "pan_link_until": False})
                text = office(self.env)._("Link ended: access changed.")
                one._message_log(body=text)

    def _pan_warn_ended_link(self):
        for one in self.filtered(lambda one: not one._pan_link_runs()):
            one.access_warning = self.env._(
                "This link ended on %s. Change that date to share it again.",
                format_date(self.env, one.pan_link_until),
            )

    @api.model
    def _get_thread_with_access(
        self, thread_id, *, hash=None, pid=None, token=None, **kwargs
    ):
        """A link opens the file, not what colleagues say about it."""
        return super()._get_thread_with_access(thread_id, **kwargs)

    # -- who decides who gets in -------------------------------------------

    @api.model
    def _pan_check_values(self, vals_list):
        """A new folder or file brings only itself.

        Its values, defaults included, may not change or move a record that is
        there already, and may only name records the user can read. Gives the
        values with those defaults in them.
        """
        names = [
            name
            for name, field in self._fields.items()
            if field.type in X2MANY or name == "inherit_group_ids"
        ]
        defaults = self.default_get(names)
        complete = [dict(defaults, **vals) for vals in vals_list]
        for vals in complete:
            for name, value in vals.items():
                field = self._fields.get(name)
                if field and field.type in X2MANY and value:
                    self._pan_check_commands(field, value)
        return complete

    @api.model
    def _pan_check_commands(self, field, commands):
        Model = self.env[field.comodel_name]
        for command in commands:
            if isinstance(command, int):
                command = Command.link(command)
            elif isinstance(command, dict):
                command = Command.create(command)
            kind = command[0]
            if kind in (Command.UNLINK, Command.CLEAR):
                continue
            if kind == Command.CREATE and field.name in MADE_ALONG:
                Model._pan_check_new([command[2]])
                Model._pan_check_values([command[2]])
                continue
            if kind in (Command.LINK, Command.SET):
                ids = [command[1]] if kind == Command.LINK else command[2]
                if not ids:
                    continue
                if field.type == "many2many":
                    Model.browse(ids).check_access("read")
                    continue
            raise AccessError(
                self.env._(
                    "A new folder or file cannot change other records (%s).",
                    field.name,
                )
            )

    @api.model
    def default_get(self, fields):
        """And no folder the user cannot open."""
        res = super().default_get(fields)
        above = res.get(self._directory_field)
        if above and not self.env.su:
            folder = self.env["dms.directory"].browse(above)
            if folder.exists() and not folder.has_access("read"):
                res[self._directory_field] = False
        return res

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            self._pan_check_values(vals_list)
        return super().create(self._pan_with_company(vals_list))

    # -- companies ---------------------------------------------------------

    @api.model
    def _pan_working_company(self):
        """The company the user works in. Like the owner: what OdooBot makes
        (the setup, a migration) is shared."""
        return not self.env.user._is_superuser() and self.env.company.id

    def _pan_companies_after_records(self):
        """{id: company it is for once it is moved out}, for what is in a
        record's folder now and so has no company itself: the record's
        company, else the one the user works in."""
        companies = {}
        for one in self.sudo():
            storage = one.storage_id
            if one.pan_company_id or not storage.inherit_access_from_parent_record:
                continue
            folder = one if one._name == "dms.directory" else one[self._directory_field]
            company_id = False
            if folder.res_model in self.env and folder.res_id:
                record = self.env[folder.res_model].sudo().browse(folder.res_id)
                if "company_id" in record._fields:
                    company_id = record.exists().company_id.id
            companies[one.id] = company_id or self._pan_working_company()
        return companies

    def copy_data(self, default=None):
        """A copy of what has no company is not open to every company because
        of that: what is in a record's folder has none, and follows the record."""
        self._pan_check_typed(default or {})
        # What is for a manager, such as who may mail there, is not copied by
        # someone else. Who opens it is said by `_pan_check_values`.
        manager = self._pan_decides_access()
        given = {"is_root_directory", *DEFAULTS_CHECKED, *(default or {})}
        vals_list = [
            {
                name: value
                for name, value in vals.items()
                if not self._pan_follows(name)
                and (manager or name in given or not self._pan_for_managers(name))
            }
            for vals in super().copy_data(default=default)
        ]
        if "pan_company_id" not in (default or {}):
            after = self._pan_companies_after_records()
            for one, vals in zip(self, vals_list, strict=True):
                if not vals.get("pan_company_id"):
                    vals["pan_company_id"] = (
                        after.get(one.id) or self._pan_working_company()
                    )
        return vals_list

    @api.model
    def _pan_company_in(self, folder, storage, company_id):
        """The company something in this folder is for.

        The folder's own company first. None in a storage that is of one
        company itself, or whose access follows the records. Else the given one.
        """
        if folder.pan_company_id:
            return folder.pan_company_id.id
        if storage.company_id or storage.inherit_access_from_parent_record:
            return False
        return company_id

    @api.model
    def _pan_with_company(self, vals_list):
        """What someone adds is for the company they work in.

        Only a manager can leave it empty, for every company: a form sends the
        empty field of anyone.
        """
        Folder = self.env["dms.directory"].sudo()
        Storage = self.env["dms.storage"].sudo()
        above = self._directory_field
        default = self.default_get([above, "pan_company_id"])
        mine = self._pan_working_company()
        may_share = self._pan_decides_access()
        out = []
        for vals in vals_list:
            folder = Folder.browse(vals.get(above, default.get(above)) or [])
            storage = folder.storage_id or Storage.browse(vals.get("storage_id") or [])
            given = dict({"pan_company_id": mine}, **default)
            given = dict(given, **vals)["pan_company_id"]
            if not given and not may_share:
                given = mine
            out.append(
                dict(vals, pan_company_id=self._pan_company_in(folder, storage, given))
            )
        return out

    def write(self, vals):
        if "pan_company_id" in vals and not self._pan_decides_access():
            company_id = vals["pan_company_id"] or False
            if any(one.pan_company_id.id != company_id for one in self.sudo()):
                raise AccessError(
                    self.env._(
                        "Only a manager of Documents can say which company a "
                        "folder or file is for."
                    )
                )
        return super().write(vals)

    def _pan_follow_company(self, after=None):
        """What is in a company's folder is that company's. `after`: what came
        out of a record's folder (_pan_companies_after_records)."""
        after = after or {}
        for one in self.sudo():
            folder = one[self._directory_field]
            company_id = one._pan_company_in(
                folder,
                one.storage_id,
                one.pan_company_id.id or after.get(one.id, False),
            )
            if folder and company_id != one.pan_company_id.id:
                one.with_context(pan_provider_echo=True).write(
                    {"pan_company_id": company_id}
                )

    @api.model
    def _pan_one_company(self):
        return self.env["res.company"].sudo().search_count([], limit=2) < 2

    def _pan_as_open_as(self, folder):
        """Whether who opens `folder`, where this is in, can open this too, as
        far as the company goes."""
        company = self.pan_company_id
        return (
            not company or company == folder.pan_company_id or self._pan_one_company()
        )

    @api.model
    def _get_permission_domain(self, operator, value, operation):
        domain = Domain(super()._get_permission_domain("in", [True], operation))
        user_env = self.sudo(False).env
        if not user_env.su:
            companies = [False, *user_env.companies.ids]
            domain &= Domain("pan_company_id", "in", companies)
        return domain if operator == "in" else ~domain

    @api.model
    def _pan_default_owner(self):
        """Who adds it, if that is a colleague: not a customer, not OdooBot."""
        user = self.env.user
        return False if user.share or user._is_superuser() else user

    @api.model
    def _get_domain_by_inheritance(self, operation):
        domain = super()._get_domain_by_inheritance(operation)
        if self.env.su or not self.env.user.share:
            return domain
        storages = self.env["dms.storage"].sudo().search([("pan_role", "=", "records")])
        if not storages:
            return domain
        field = "storage_id"
        if self._name != "dms.directory":
            field = f"{self._directory_field}.storage_id"
        return Domain.AND([Domain(domain), Domain(field, "not in", storages.ids)])

    def _compute_permissions(self):
        """Keep what is typed in a form that is not saved yet.

        dms empties the cache of the records first. For a record that is only in
        the cache that throws away its values, such as the folder a new file is
        made in.
        """
        in_form = self.filtered(lambda one: not one.id)
        for one in in_form:
            saved = one._origin
            for name in ("create", "read", "unlink", "write"):
                field = f"permission_{name}"
                one[field] = saved[field] if saved else True
        saved = self - in_form
        return super(DmsSecurityMixin, saved)._compute_permissions() if saved else None
