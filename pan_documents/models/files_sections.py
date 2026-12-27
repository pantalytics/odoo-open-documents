# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The sections above the folder tree, and what they need: a star of one's own on a
file, what one opened last, and a folder that only its owner opens."""

from datetime import timedelta

from odoo import Command, api, fields, models
from odoo.addons.dms.tools.file import unique_name
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain
from odoo.tools import SQL

RECENT_DAYS = 30
RECENT_FILES = 200


class PanDocumentsOpened(models.Model):
    """When someone last opened a file. For their own Recent, so nobody has access."""

    _name = "pan.documents.opened"
    _description = "File opened"
    _log_access = False

    file_id = fields.Many2one("dms.file", required=True, index=True, ondelete="cascade")
    user_id = fields.Many2one("res.users", required=True, ondelete="cascade")
    date = fields.Datetime(required=True, index=True)

    _user_file = models.Constraint("UNIQUE (user_id, file_id)")

    @api.autovacuum
    def _gc_opened(self):
        before = fields.Datetime.now() - timedelta(days=RECENT_DAYS)
        self.sudo().search([("date", "<", before)]).unlink()


class DmsSecurityMixin(models.AbstractModel):
    _inherit = "dms.security.mixin"

    pan_section = fields.Selection(
        "_selection_pan_section",
        string="Sections",
        compute="_compute_pan_section",
        search="_search_pan_section",
    )

    @api.model
    def _selection_pan_section(self):
        _ = self.env._
        return [
            ("mine", _("My Drive")),
            ("shared", _("Shared with me")),
            ("recent", _("Recent")),
            ("starred", _("Starred")),
            ("trash", _("Trash")),
        ]

    def _compute_pan_section(self):
        """Something can be in more than one: this is only to search on."""
        self.pan_section = False

    @api.model
    def _search_pan_section(self, operator, value):
        if operator != "in":
            return NotImplemented
        return Domain.OR(self._pan_section_domain(one) for one in value)

    @api.model
    def _pan_section_domain(self, section):
        if section == "mine":
            folder = self.env["pan.documents.setup"]._pan_personal_folder(self.env.user)
            field = "id" if self._name == "dms.directory" else self._directory_field
            return Domain(field, "child_of", folder.ids) if folder else Domain.FALSE
        if section == "shared":
            return Domain(self._pan_shared_with_me_domain())
        if section == "trash":
            return Domain("pan_trash_date", "!=", False)
        return Domain.TRUE  # no section

    @api.model
    def _pan_shared_with_me_domain(self):
        """What others opened to the user in person. Rights per person come with
        sharing, which extends this; here a file that is "Only for" some people."""
        return Domain.FALSE

    @api.model
    def _pan_section_in(self, domain):
        """The section a search is in."""
        for condition in Domain(domain or []).iter_conditions():
            if condition.field_expr == "pan_section":
                value = condition.value
                found = [value] if isinstance(value, str) else list(value or [])
                if condition.operator in ("=", "in") and len(found) == 1:
                    return found[0]
        return None

    @api.model
    def _search(self, domain, offset=0, limit=None, order=None, **kwargs):
        if self._pan_section_in(domain) == "trash":
            self = self.with_context(active_test=False)
        return super()._search(domain, offset, limit, order, **kwargs)


class DmsFile(models.Model):
    _inherit = "dms.file"

    pan_star_user_ids = fields.Many2many(
        "res.users",
        "pan_dms_file_star_rel",
        "file_id",
        "user_id",
        string="Starred by",
        copy=False,
        readonly=True,
    )
    pan_starred = fields.Boolean(
        string="Starred",
        compute="_compute_pan_starred",
        inverse="_inverse_pan_starred",
        search="_search_pan_starred",
        readonly=False,
    )

    @property
    def _pan_follow_fields(self):
        return super()._pan_follow_fields | {"pan_star_user_ids"}

    @api.depends_context("uid")
    @api.depends("pan_star_user_ids")
    def _compute_pan_starred(self):
        mine = self.sudo().search(
            [
                ("id", "in", self.ids),
                ("pan_star_user_ids", "in", [self.env.uid]),
                ("active", "in", [True, False]),
            ]
        )
        for dms_file in self:
            dms_file.pan_starred = dms_file._origin.id in mine.ids

    def _inverse_pan_starred(self):
        for dms_file in self:
            dms_file._pan_star(dms_file.pan_starred)

    @api.model
    def _search_pan_starred(self, operator, value):
        if operator != "in":
            return NotImplemented
        return Domain("pan_star_user_ids", "any!", [("id", "=", self.env.uid)])

    def write(self, vals):
        """A star is for oneself: reading the file is enough, and it is no change
        of the file."""
        if "pan_starred" in vals:
            vals = dict(vals)
            self._pan_star(vals.pop("pan_starred"))
            if not vals:
                return True
        return super().write(vals)

    def _pan_star(self, on):
        self.check_access("read")
        if on:
            query = """
                INSERT INTO pan_dms_file_star_rel (file_id, user_id)
                SELECT id, %s FROM dms_file WHERE id = ANY(%s)
                ON CONFLICT DO NOTHING
            """
        else:
            query = """
                DELETE FROM pan_dms_file_star_rel
                WHERE user_id = %s AND file_id = ANY(%s)
            """
        self.env.cr.execute(query, [self.env.uid, self.ids])
        self.invalidate_model(["pan_star_user_ids", "pan_starred"])

    def pan_opened(self):
        """Told by the screens when someone opens or previews a file."""
        self.check_access("read")
        self.env.cr.execute(
            """
            INSERT INTO pan_documents_opened (file_id, user_id, date)
            SELECT id, %s, now() at time zone 'UTC' FROM dms_file WHERE id = ANY(%s)
            ON CONFLICT (user_id, file_id) DO UPDATE SET date = EXCLUDED.date
            """,
            [self.env.uid, self.ids],
        )
        return True

    @api.model
    def _pan_recent_ids(self):
        """What the user opened or changed, the last one first."""
        self.flush_model(["write_uid", "write_date"])
        self.env["pan.documents.opened"].sudo().flush_model()
        self.env.cr.execute(
            """
            SELECT id FROM (
                SELECT file_id AS id, date FROM pan_documents_opened
                WHERE user_id = %(uid)s
                UNION ALL
                SELECT id, write_date FROM dms_file WHERE write_uid = %(uid)s
            ) used
            WHERE date > now() at time zone 'UTC' - %(days)s * interval '1 day'
            GROUP BY id ORDER BY max(date) DESC, id DESC LIMIT %(files)s
            """,
            {"uid": self.env.uid, "days": RECENT_DAYS, "files": RECENT_FILES},
        )
        return [file_id for (file_id,) in self.env.cr.fetchall()]

    @api.model
    def _pan_section_domain(self, section):
        if section == "recent":
            return Domain("id", "in", self._pan_recent_ids())
        if section == "starred":
            return Domain("pan_starred", "=", True)
        return super()._pan_section_domain(section)

    @api.model
    def _pan_shared_with_me_domain(self):
        groups = self.env["dms.access.group"].sudo()
        groups = groups.search([("explicit_user_ids", "in", [self.env.uid])])
        return super()._pan_shared_with_me_domain() | (
            Domain("pan_access_group_ids", "in", groups.ids)
            & Domain("pan_owner_id", "!=", self.env.uid)
        )

    @api.model
    def _search(self, domain, offset=0, limit=None, order=None, **kwargs):
        query = super()._search(domain, offset, limit, order, **kwargs)
        # The order the screens ask for when nobody chose another one.
        if order in ("", "name asc") and self._pan_section_in(domain) == "recent":
            query.order = SQL(
                "array_position(%s::int[], %s)",
                self._pan_recent_ids(),
                SQL.identifier(self._table, "id"),
            )
        return query

    @api.model
    def _search_panel_directory(self, **kwargs):
        """dms takes the first category for the folder."""
        for name in ("category_domain", "search_domain"):
            for leaf in kwargs.get(name) or []:
                if isinstance(leaf, (list, tuple)) and leaf[0] == "directory_id":
                    return leaf[1], leaf[2]
        return None, None


class DmsDirectory(models.Model):
    _inherit = "dms.directory"

    pan_personal_user_id = fields.Many2one(
        "res.users",
        string="Personal folder of",
        copy=False,
        readonly=True,
        index="btree_not_null",
        ondelete="set null",
    )
    _pan_one_personal_folder = models.UniqueIndex(
        "(pan_personal_user_id) WHERE pan_personal_user_id IS NOT NULL",
        "Someone has one personal folder.",
    )

    @property
    def _pan_follow_fields(self):
        return super()._pan_follow_fields | {"pan_personal_user_id"}

    @api.model
    def _selection_pan_section(self):
        sections = super()._selection_pan_section()
        return [one for one in sections if one[0] != "recent"]

    @api.model
    def _pan_section_domain(self, section):
        if section == "starred":
            return Domain("starred", "=", True)
        if section == "trash":
            # What went along with a folder is in that folder.
            return super()._pan_section_domain(section) & Domain(
                "pan_trashed_with_id", "=", False
            )
        return super()._pan_section_domain(section)

    @api.model
    def pan_my_drive(self):
        """The id of the user's own folder, made when it is used first."""
        if not self.env.user.has_group("dms.group_dms_user"):
            raise AccessError(self.env._("Documents is for internal users."))
        Setup = self.env["pan.documents.setup"]
        return Setup._pan_personal_folder(self.env.user, make=True).id

    def _pan_is_personal(self):
        return bool(self.sudo().root_directory_id.pan_personal_user_id)


class DmsSecurityMixinPersonal(models.AbstractModel):
    _inherit = "dms.security.mixin"

    @api.model
    def _pan_company_in(self, folder, storage, company_id):
        """What is in someone's own folder is of no company: they open it from
        every company they work in."""
        if folder._pan_is_personal():
            return False
        return super()._pan_company_in(folder, storage, company_id)

    def write(self, vals):
        """Into one's own folder means away for the others: only who may delete
        it does that."""
        above = self._directory_field
        if vals.get(above) and not self.env.su:
            folder = self.env["dms.directory"].sudo().browse(vals[above]).exists()
            own = folder.root_directory_id
            if own.pan_personal_user_id:
                self.filtered(
                    lambda one: one.sudo().root_directory_id != own
                )._pan_check_may_take()
        return super().write(vals)

    def _pan_check_may_take(self):
        if self._name == "dms.directory":
            self._pan_check_may_trash_all()
        else:
            self._pan_check_may_trash()


class PanDocumentsSetup(models.AbstractModel):
    _inherit = "pan.documents.setup"

    @api.model
    def _pan_personal_folder(self, user, make=False):
        """The folder only this person opens. Also for a migration, as superuser."""
        Directory = self.env["dms.directory"].sudo()
        everything = Directory.with_context(active_test=False)
        mine = [("pan_personal_user_id", "=", user.id)]
        folder = everything.search(mine, limit=1)
        if folder or not make:
            return folder.with_context(active_test=True)
        self._pan_one_at_a_time(user)
        storage = self.env["dms.storage"].sudo()
        storage = storage.search([("pan_role", "=", "company")], limit=1)
        if not storage:
            raise UserError(self.env._("Documents has no storage for your files."))
        user = user.sudo()
        name = self._pan_clean_name(user.name, "user")
        group = self.env["dms.access.group"].sudo()
        group = group.create(
            {
                "name": name,
                "perm_create": True,
                "perm_write": True,
                "perm_unlink": True,
                "explicit_user_ids": [Command.set(user.ids)],
            }
        )
        roots = [("is_root_directory", "=", True), ("storage_id", "=", storage.id)]
        folder = Directory.create(
            {
                "name": unique_name(name, Directory.search(roots).mapped("name")),
                "is_root_directory": True,
                "storage_id": storage.id,
                "inherit_group_ids": False,
                "group_ids": [Command.set(group.ids)],
                "pan_owner_id": user.id,
                "pan_company_id": False,
                "pan_personal_user_id": user.id,
            }
        )
        self.env.flush_all()  # who is in the access group is known after that
        return folder
