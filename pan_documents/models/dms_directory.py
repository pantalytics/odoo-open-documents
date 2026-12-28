# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging

from odoo import api, fields, models
from odoo.addons.dms.tools.file import check_name
from odoo.addons.mail.tools.alias_error import AliasError
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Domain

from .pan_documents_fields import ids_after

_logger = logging.getLogger(__name__)

# Who opens a folder: its access groups, or the record it belongs to.
ACCESS_FIELDS = {
    "group_ids",
    "complete_group_ids",
    "inherit_group_ids",
    "is_root_directory",
    "model_id",
    "pan_role",
    "res_id",
    "res_model",
}
OPERATIONS = ("read", "create", "write", "unlink")


class DmsDirectory(models.Model):
    _inherit = "dms.directory"

    _pan_user_fields = frozenset(
        {
            "name",
            "code",
            "color",
            "image_1920",
            "parent_id",
            "category_id",
            "tag_ids",
            "starred",
            "child_directory_ids",
            "file_ids",
            "pan_owner_id",
            "pan_link_until",
            "pan_company_id",  # its own check: a manager, or the same
            "activity_ids",
            "activity_summary",
            "activity_type_id",
        }
    )
    _pan_follow_fields = frozenset(
        {"complete_name", "parent_path", "root_directory_id"}
    )

    # Each new folder searches its mail alias on alias_id. Without an index
    # that read every folder. (`name` and `parent_id` have one from dms.)
    alias_id = fields.Many2one(index=True)

    pan_owner_id = fields.Many2one(
        "res.users",
        string="Owner",
        index=True,
        default=lambda self: self._pan_default_owner(),
    )
    pan_role = fields.Selection(
        [
            ("company", "Company"),
            ("inbox", "Inbox"),
            ("purchases", "Purchases"),
            ("customers", "Customers"),
            ("projects", "Projects"),
            ("sales", "Sales"),
            ("work_orders", "Work Orders"),
        ],
        string="Documents Pro role",
        readonly=True,
        copy=False,
        help="Set on the folders Documents Pro made, so it finds them again "
        "after a rename.",
    )

    @api.constrains("name")
    def _check_name(self):
        """dms's rule, asked of the database: no two siblings with one name.

        dms loads every sibling and compares their display names in Python,
        so a folder under Customers cost the whole of Customers. Siblings
        share a parent, so equal display names are an equal name and code,
        which one search finds.
        """
        Directory = self.sudo()
        for record in self:
            if self.env.context.get("check_name", True) and not check_name(record.name):
                raise ValidationError(self.env._("The directory name is invalid."))
            if record.is_root_directory:
                siblings = [
                    ("is_root_directory", "=", True),
                    ("storage_id", "=", record.storage_id.id),
                ]
            else:
                siblings = [("parent_id", "=", record.parent_id.id)]
            if Directory.search_count(
                siblings
                + [
                    ("name", "=", record.name),
                    ("code", "=", record.code),
                    ("id", "!=", record.id),
                ],
                limit=1,
            ):
                raise ValidationError(
                    self.env._("A directory with the same name already exists.")
                )

    @api.constrains("storage_id", "model_id")
    def _check_storage_id_attachment_model_id(self):
        """dms speaks of a model and a record, to who only wants a subfolder."""
        for folder in self:
            if (
                folder.storage_id.save_type == "attachment"
                and not folder.is_root_directory
                and not folder.res_id
            ):
                raise ValidationError(
                    self.env._(
                        "You cannot make a folder here: each customer, project or "
                        "order has one."
                    )
                )
        return super()._check_storage_id_attachment_model_id()

    def init(self):
        """Up to 19.0.1.3.0 there was an index on the full path of a folder.
        PostgreSQL refuses a value over 2704 bytes in it, so a deep folder could
        not be made. An uninstall of that version left it too, so this is no
        migration."""
        self.env.cr.execute("DROP INDEX IF EXISTS dms_directory__complete_name_index")

    # -- who opens it ------------------------------------------------------

    @api.model
    def _pan_refuse_access(self):
        raise AccessError(
            self.env._(
                "Only a manager of Documents can say who opens a folder. Leave "
                "its groups as they are: it opens for the people of the folder "
                "it is in."
            )
        )

    @api.model
    def _pan_check_values(self, vals_list):
        complete = super()._pan_check_values(vals_list)
        if not self._pan_decides_access():
            for vals in complete:
                named = any(
                    ids_after(vals.get(name)) != set()
                    for name in ("group_ids", "complete_group_ids")
                )
                if named or vals.get("pan_role") or not vals["inherit_group_ids"]:
                    self._pan_refuse_access()
        return complete

    def _pan_check_access_values(self, vals):
        """Writing what a folder has already is no change."""
        if not ACCESS_FIELDS & set(vals) or self._pan_decides_access():
            return
        for folder in self.sudo():
            for name in ACCESS_FIELDS & set(vals):
                field, value = self._fields[name], vals[name]
                now = folder[name]
                if field.type == "many2many":
                    same = ids_after(value, now.ids) == set(now.ids)
                else:
                    same = (field.convert_to_write(now, folder) or False) == (
                        value or False
                    )
                if not same:
                    self._pan_refuse_access()

    def _pan_people(self):
        """{operation: ids of the people who may do that here}"""
        groups = self.sudo().complete_group_ids
        return {
            operation: set(
                groups.filtered(
                    lambda g, op=operation: op == "read" or g[f"perm_inclusive_{op}"]
                ).users.ids
            )
            for operation in OPERATIONS
        }

    def _pan_check_not_wider(self, before):
        """A move opens a folder to nobody new, unless a manager moves it."""
        for folder in self:
            people, company = before[folder.id]
            now = folder._pan_people()
            if any(now[operation] - people[operation] for operation in OPERATIONS) or (
                company and company != folder.sudo().pan_company_id
            ):
                raise AccessError(
                    self.env._(
                        "Moving %(folder)s there gives people rights they do not "
                        "have in it now. Ask a manager of Documents to move it.",
                        folder=folder.sudo().name,
                    )
                )

    def copy_data(self, default=None):
        """What is in a folder keeps its name in the copy."""
        along = self.env.context.get("pan_copied_along")
        inside = self.with_context(pan_copied_along=True)
        vals_list = super(DmsDirectory, inside).copy_data(default)
        if along:
            for folder, vals in zip(self, vals_list, strict=True):
                vals["name"] = folder.name
        return vals_list

    def _pan_check_not_into_a_record(self, parent_id):
        """A record that is deleted takes its folder along, with all in it: the
        folder of another record is not put in there."""
        parent = self.sudo().browse(parent_id or [])
        record = (parent.res_model, parent.res_id)
        for folder in self.sudo() if parent.res_id else ():
            if folder.res_id and (folder.res_model, folder.res_id) != record:
                raise UserError(
                    self.env._(
                        "%s is the folder of a customer, project or order: it "
                        "stays where it is.",
                        folder.name,
                    )
                )

    @api.model_create_multi
    def create(self, vals_list):
        self._pan_check_new(vals_list)
        return super().create(vals_list)

    def _pan_with_link(self):
        File = self.env["dms.file"].sudo().with_context(active_test=False)
        inside = Domain("id", "child_of", self.ids) & self._pan_shared_domain()
        files = Domain("directory_id", "child_of", self.ids) & File._pan_shared_domain()
        # Also in the trash: its shares work again when it is restored.
        folders = self.sudo().with_context(active_test=False).search(inside)
        return [folders.with_env(self.sudo().env), File.search(files)]

    def write(self, vals):
        if set(vals) == {"starred"} and not self.env.su:
            # For oneself, so reading the folder is enough.
            self.check_access("read")
            return self.sudo().write(vals)
        self._pan_check_access_values(vals)
        self._pan_check_changed(vals)
        closing = {"parent_id", "group_ids", "inherit_group_ids", "pan_company_id"}
        with self._pan_ends_links(closing & set(vals)):
            return self._pan_write(vals)

    def _pan_write(self, vals):
        moved = "parent_id" in vals
        if moved and not self.env.su:
            self._pan_check_not_into_a_record(vals["parent_id"])
        before = {}
        if moved and not self._pan_decides_access():
            before = {
                one.id: (one._pan_people(), one.sudo().pan_company_id) for one in self
            }
        after = {}
        if moved and "pan_company_id" not in vals:
            after = self._pan_companies_after_records()
        res = super().write(vals)
        if moved or "pan_company_id" in vals:
            self._pan_follow_company(after)
            inside = self.sudo().with_context(active_test=False)
            inside = inside.filtered("pan_company_id")
            inside.child_directory_ids._pan_follow_company()
            inside.file_ids._pan_follow_company()
        if moved:
            # dms asks only for write access to what is moved.
            self.flush_recordset()
            self._check_access_dms_record("create")
            if before:
                self._pan_check_not_wider(before)
        return res

    def unlink(self):
        """With the archived files, and not when it holds what one cannot see."""
        full = self.with_context(active_test=False)
        for model, field in (
            ("dms.file", "directory_id"),
            ("dms.directory", "parent_id"),
        ):
            inside = full.env[model]
            domain = [(field, "in", self.ids)]
            hidden = inside.sudo().search(domain) - inside.search(domain).sudo()
            if hidden:
                raise UserError(
                    self.env._(
                        "%s holds files or folders you cannot open, so you cannot "
                        "delete it.",
                        ", ".join(hidden[field].mapped("name")),
                    )
                )
        return super(DmsDirectory, full).unlink()

    # -- links -------------------------------------------------------------

    def _pan_link_opens(self, token_folder):
        """Whether the link of `token_folder` opens this folder.

        It opens what everyone who can open that folder can open: not a
        folder with its own access, nor what is below one. A record's folder
        holds the files of internal notes, so no link opens it.
        """
        folder = self.sudo()
        seen = set()
        while folder and folder.id not in seen:
            if folder.storage_id.pan_role == "records":
                return False
            if folder == token_folder:
                return True
            parent = folder.parent_id
            if not folder.inherit_group_ids or not folder._pan_as_open_as(parent):
                return False
            seen.add(folder.id)
            folder = parent
        return False

    @api.model
    def _pan_of_link(self, access_token):
        """The folder this is the link of, if it did not end."""
        if not access_token or "\0" in access_token:
            return self.browse()
        folder = self.sudo().search([("access_token", "=", access_token)], limit=1)
        return folder.filtered(lambda f: f._pan_link_answers())

    def check_access_token(self, access_token=False):
        token_folder = self._pan_of_link(access_token)
        return bool(self and token_folder) and all(
            folder._pan_link_opens(token_folder) for folder in self
        )

    @api.depends_context("uid")
    @api.depends("pan_link_until")
    def _compute_access_warning(self):
        super()._compute_access_warning()
        self._pan_warn_ended_link()
        for folder in self.filtered(
            lambda f: f.sudo().storage_id.pan_role == "records"
        ):
            folder.access_warning = folder._pan_no_link()

    @api.model
    def _pan_no_link(self):
        return self.env._(
            "The files of a customer, project or order are not shared by link: "
            "the attachments of internal notes are among them. Put what may be "
            "shared in another folder and share that."
        )

    def get_portal_url(self, *args, **kwargs):
        self.ensure_one()
        self.check_access("read")
        if self.sudo().storage_id.pan_role == "records":
            raise UserError(self._pan_no_link())
        return super().get_portal_url(*args, **kwargs)

    def _pan_adopt_address(self, alias_id, name, contact, domain_id):
        """Mail to an address that is there already makes files in this folder.
        For a migration, as superuser. False when something else uses it.

        `alias_id` is the alias that had the address; it loses it.
        """
        self.ensure_one()
        Alias = self.env["mail.alias"]
        same = [("alias_name", "=", name), ("alias_domain_id", "=", domain_id)]
        if Alias.search_count(same + [("id", "!=", alias_id)], limit=1):
            return False
        Alias.browse(alias_id).exists().alias_name = False
        contacts = dict(self._fields["alias_contact"]._description_selection(self.env))
        self.write(
            {
                "alias_name": name,
                "alias_process": "files",
                "alias_contact": contact if contact in contacts else "followers",
            }
        )
        return True

    @api.model
    def message_new(self, msg_dict, custom_values=None):
        """A mail makes a folder as superuser: the defaults of the address do
        not say who opens it, and bring no other records along."""
        values = {
            name: value
            for name, value in (custom_values or {}).items()
            if name not in ACCESS_FIELDS
            and name in self._fields
            and self._fields[name].type not in ("one2many", "many2many")
        }
        return super().message_new(msg_dict, custom_values=values)

    def _pan_mail_refused(self, msg_dict):
        """Whether this sender may not add files here by answering a mail.

        The rule of the address of this folder, or of the nearest folder above
        that has one. Without any address: colleagues only.
        """
        folder = self.sudo()
        while folder and not folder.alias_name:
            folder = folder.parent_id
        if folder:
            return bool(folder._alias_get_error(None, msg_dict, folder.alias_id))
        return not self._pan_is_colleague(msg_dict)

    @api.model
    def _pan_is_colleague(self, msg_dict):
        author = self.env["res.partner"].sudo().browse(msg_dict.get("author_id"))
        return bool(author.user_ids.filtered(lambda user: not user.share))

    def _process_message(self, msg_dict, extra_values=False):
        """An answer to a mail reaches the folder without passing its address,
        so the sender is checked here as well."""
        if self._pan_mail_refused(msg_dict):
            _logger.info(
                "Documents Pro: no files taken from a mail to folder %s, its "
                "sender may not add files there",
                self.id,
            )
            return
        # One file dms does not take would stop the whole mail.
        folder = self.with_context(pan_free_names=True)
        File = self.env["dms.file"].sudo()
        taken, left = [], []
        for attachment in msg_dict["attachments"]:
            content = attachment.content
            content = content.encode() if isinstance(content, str) else content
            why = File._pan_not_taken(attachment.fname, len(content), content=content)
            if why:
                left.append((attachment.fname, why))
            else:
                taken.append(attachment)
        res = super(DmsDirectory, folder)._process_message(
            dict(msg_dict, attachments=taken), extra_values=extra_values
        )
        File._pan_log_left_out(self, left)
        return res

    def _alias_get_error(self, message, message_dict, alias):
        """The documents@ address takes mail from colleagues only.

        The alias itself accepts known contacts ("partners"): Odoo 19 has no
        employees-only setting. Every customer is a known contact and the
        From header is not authenticated, so a contact who is not an
        internal user is refused here.
        """
        error = super()._alias_get_error(message, message_dict, alias)
        if error:
            return error
        inbox = self.sudo().search([("pan_role", "=", "inbox")], limit=1)
        if not inbox or alias != inbox.alias_id:
            return False
        if not self._pan_is_colleague(message_dict):
            return AliasError(
                "error_pan_documents_colleagues",
                self.env._("restricted to colleagues"),
            )
        return False
