# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Every change to a file is told to its storage's cloud provider, if any.

A provider call runs inside the user's transaction, in a savepoint. When it
fails, the failure is logged and kept on the file (`pan_sync_error`) and the
user's action (a chatter post, a mail to documents@, an upload) goes on.
See `pan.documents.storage.provider` for what a provider may do there.
"""

import logging
import os
import re

from odoo import api, fields, models
from odoo.addons.dms.tools.file import check_name, guess_extension
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import consteq, human_size
from odoo.tools.constants import PREFETCH_MAX

from .languages import office

_logger = logging.getLogger(__name__)

CONTENT_FIELDS = {"content"}
# What a second attachment on the same bytes does not take over.
NOT_SHARED = {
    "id",
    "res_model",
    "res_id",
    "res_field",
    "access_token",
    "public",
    "pan_left_documents",
}
NUMBER = re.compile(r"\(\d+\)$")


def numbered_name(name, taken):
    """`name`, or the first of name(1), name(2) that is not taken. In 255 bytes,
    the longest name a file can have: a long one loses its last letters."""
    if name not in taken:
        return name
    stem, extension = os.path.splitext(name)
    if len(extension.encode()) > 20:
        stem, extension = name, ""
    stem = NUMBER.sub("", stem).encode()
    number = 1
    while True:
        end = f"({number}){extension}"
        free = stem[: 255 - len(end.encode())].decode(errors="ignore") + end
        if free not in taken:
            return free
        number += 1


class DmsFile(models.Model):
    _inherit = "dms.file"

    _pan_user_fields = frozenset(
        {
            "name",
            "active",
            "content",
            "directory_id",
            "attachment_id",  # _pan_check_attachment: one the user can read
            "category_id",
            "tag_ids",
            "color",
            "image_1920",
            "locked_by",  # _pan_check_lock: in one's own name
            "pan_url",
            "pan_owner_id",
            "pan_partner_id",
            "pan_record_ref",
            "pan_access_group_ids",
            "pan_link_until",
            "pan_starred",
            "pan_company_id",  # its own check: a manager, or the same
            "activity_ids",
            "activity_summary",
            "activity_type_id",
        }
    )
    _pan_follow_fields = frozenset(
        {
            "root_directory_id",
            "size",
            "checksum",
            "content_file",
            "content_binary",
            "pan_of_model",
            "pan_of_id",
            "pan_remote_ref",
            "pan_sync_error",
        }
    )

    # A link has no content; the form still asks for one or the other.
    content = fields.Binary(required=False)
    pan_url = fields.Char(
        string="Link",
        help="A web address kept between the files, instead of a file.",
    )
    pan_owner_id = fields.Many2one(
        "res.users",
        string="Owner",
        index=True,
        default=lambda self: self._pan_default_owner(),
        tracking=True,
    )
    pan_partner_id = fields.Many2one(
        "res.partner", string="Contact", index=True, tracking=True
    )
    pan_record_ref = fields.Reference(
        selection=lambda self: self._get_ref_selection(),
        string="Linked to",
        help="The record this file is about. It does not change who can open the file.",
    )
    pan_access_group_ids = fields.Many2many(
        "dms.access.group",
        "pan_dms_file_access_group_rel",
        "file_id",
        "group_id",
        string="Only for",
        ondelete="restrict",
        bypass_search_access=True,
        help="Empty: everyone who can open the folder can open this file. "
        "Filled: only the people of these access groups who can also open the "
        "folder, and they need the right to change or delete in both.",
    )
    pan_remote_ref = fields.Char(
        string="Cloud reference",
        copy=False,
        readonly=True,
        help="The id of this file at the storage's cloud provider.",
    )
    pan_sync_error = fields.Char(
        string="Cloud sync error",
        copy=False,
        readonly=True,
        help="Why the last change of this file did not reach the cloud drive.",
    )

    def _pan_provider_name(self):
        storage = self.sudo().storage_id
        provider = storage and storage._pan_provider()
        return provider._name if provider is not None else None

    def _pan_by_provider(self):
        """{provider: files} for the files whose storage has one."""
        result = {}
        for dms_file in self:
            name = dms_file._pan_provider_name()
            if name:
                result.setdefault(name, self.browse())
                result[name] |= dms_file
        return result

    def _pan_echo(self, values):
        self.sudo().with_context(pan_provider_echo=True).write(values)

    def _pan_call(self, provider_name, method, *args):
        """Call the provider for this one file. True when it went through."""
        self.ensure_one()
        provider = self.env[provider_name].sudo()
        try:
            with self.env.cr.savepoint():
                result = getattr(provider, method)(self.sudo(), *args)
        except Exception as error:
            _logger.exception(
                "Documents Pro: %s %s failed for file %s",
                provider_name,
                method,
                self.id,
            )
            self._pan_echo({"pan_sync_error": f"{method}: {error}"[:500]})
            return False, None
        if self.pan_sync_error:
            self._pan_echo({"pan_sync_error": False})
        return True, result

    def _pan_upload(self):
        for name, files in self._pan_by_provider().items():
            for dms_file in files:
                ok, ref = dms_file._pan_call(name, "_upload")
                if ok and ref and ref != dms_file.pan_remote_ref:
                    dms_file._pan_echo({"pan_remote_ref": ref})

    def _pan_size_from_attachment(self):
        """dms leaves size and checksum empty on a file that links a chatter
        attachment, so the list showed 0 bytes. The attachment knows both."""
        for dms_file in self.sudo().filtered(lambda f: f.attachment_id and not f.size):
            dms_file._pan_echo(
                {
                    "size": dms_file.attachment_id.file_size,
                    "checksum": dms_file.attachment_id.checksum,
                }
            )

    # -- links -----------------------------------------------------------

    @api.constrains("pan_url")
    def _check_pan_url(self):
        for dms_file in self.filtered("pan_url"):
            if not dms_file.pan_url.lower().startswith(("http://", "https://")):
                raise ValidationError(
                    self.env._("A link starts with http:// or https://.")
                )

    @api.depends("pan_url")
    def _compute_mimetype(self):
        self = self.with_context(bin_size=False)  # a form asks for sizes
        links = self.filtered(lambda f: f.pan_url and not f.content)
        links.mimetype = "text/uri-list"
        return super(DmsFile, self - links)._compute_mimetype()

    @api.depends("pan_url")
    def _compute_extension(self):
        self = self.with_context(bin_size=False)
        links = self.filtered(lambda f: f.pan_url and not f.content)
        links.extension = False
        return super(DmsFile, self - links)._compute_extension()

    # -- access ----------------------------------------------------------

    def check_access(self, operation):
        """In batches: above PREFETCH_MAX files, the look at their folders in dms
        asks for this check again, without end."""
        if len(self) <= PREFETCH_MAX:
            return super().check_access(operation)
        for start in range(0, len(self), PREFETCH_MAX):
            self[start : start + PREFETCH_MAX].check_access(operation)

    @api.model
    def _get_permission_domain(self, operator, value, operation):
        """A file marked "Only for" is narrower than its folder, never wider."""
        domain = super()._get_permission_domain("in", [True], operation)
        user_env = self.sudo(False).env
        if not user_env.su:
            groups = [("users", "in", [user_env.uid])]
            if operation != "read":
                groups.append((f"perm_inclusive_{operation}", "=", True))
            Group = self.env["dms.access.group"].sudo()
            # A group made in this transaction has its people computed on flush.
            Group.flush_model(["users"])
            allowed = Group.search(groups)
            domain = Domain(domain) & (
                Domain("pan_access_group_ids", "=", False)
                | Domain("pan_access_group_ids", "in", allowed.ids)
            )
        return domain if operator == "in" else ~Domain(domain)

    def check_access_token(self, access_token=False):
        """What the link opens: this file by its own link, or by the link of a
        folder when everyone who can open that folder can open this file.
        No link opens a file in the folder of a record, or an archived one."""
        dms_file = self.sudo()
        if not access_token or "\0" in access_token or not dms_file.exists().active:
            return False
        folder = dms_file.directory_id
        if folder.storage_id.pan_role == "records":
            return False
        if dms_file.access_token and consteq(dms_file.access_token, access_token):
            return dms_file._pan_link_answers()
        token_folder = folder._pan_of_link(access_token)
        return (
            bool(token_folder)
            and not dms_file.pan_access_group_ids
            and dms_file._pan_as_open_as(folder)
            and folder._pan_link_opens(token_folder)
        )

    @api.depends("pan_link_until")
    def _compute_access_warning(self):
        super()._compute_access_warning()
        self._pan_warn_ended_link()
        for one in self.filtered(lambda f: f.sudo().storage_id.pan_role == "records"):
            one.access_warning = one.directory_id._pan_no_link()

    def get_portal_url(self, *args, **kwargs):
        self.ensure_one()
        self.check_access("read")
        if self.sudo().storage_id.pan_role == "records":
            raise UserError(self.sudo().directory_id._pan_no_link())
        return super().get_portal_url(*args, **kwargs)

    @api.depends("content_binary", "content_file", "attachment_id")
    def _compute_content(self):
        """Whoever can open the file can read it, also when it is the
        attachment of a record they cannot open.

        The folders of customers, projects and orders follow the record's own
        access, so there the attachment is read as the user, as dms does. So is
        one that is only chosen in a form: `_pan_check_attachment` did not see it.
        """
        linked = self.filtered(
            lambda f: (
                f.attachment_id
                and f.attachment_id == f._origin.sudo().attachment_id
                and f.sudo().storage_id.save_type != "attachment"
            )
        )
        for dms_file, sudo_file in zip(linked, linked.sudo(), strict=True):
            super(DmsFile, sudo_file)._compute_content()
            dms_file.content = sudo_file.content
        return super(DmsFile, self - linked)._compute_content()

    def _pan_audience(self):
        people, company, of_record = super()._pan_audience()
        only_for = self.sudo().pan_access_group_ids
        if only_for:
            people &= set(only_for.users.ids)
        return people, company, of_record

    @api.model
    def search_panel_select_multi_range(self, field_name, **kwargs):
        """The tags and categories of the files the user can open, no others."""
        if field_name not in ("tag_ids", "category_id"):
            return super().search_panel_select_multi_range(field_name, **kwargs)
        operator, folder = self._search_panel_directory(**kwargs)
        domain = [("directory_id", operator, folder)] if folder else []
        counts = {
            value: count
            for value, count in self._read_group(domain, [field_name], ["__count"])
            if value
        }
        if field_name == "category_id":
            used = [("id", "in", [category.id for category in counts])]
            kwargs["comodel_domain"] = Domain(kwargs.get("comodel_domain") or []) & (
                Domain(used)
            )
            return super().search_panel_select_multi_range(field_name, **kwargs)
        tags = self.env["dms.tag"].union(*counts).filtered("category_id")
        return [
            {
                "id": tag.id,
                "name": tag.name,
                "group_id": tag.category_id.id,
                "group_name": tag.category_id.name,
                "count": counts[tag],
            }
            for tag in tags.sorted(
                lambda t: (t.category_id.name, t.category_id.id, t.name, t.id)
            )
        ]

    def _pan_check_attachment(self, vals_list):
        """Pointing a file at an attachment shows its content to everyone who
        can open the file, so it takes read access to that attachment."""
        ids = [vals["attachment_id"] for vals in vals_list if vals.get("attachment_id")]
        if ids and not self.env.su:
            self.env["ir.attachment"].browse(ids).check_access("read")

    def _pan_check_lock(self, vals_list):
        """One locks a file in one's own name."""
        for vals in vals_list:
            who = vals.get("locked_by")
            if who and not self.env.su and who != self.env.uid:
                if any(one.locked_by.id != who for one in self.sudo() or [self]):
                    raise AccessError(
                        self.env._("You can lock a file only in your own name.")
                    )

    def unlock(self):
        """A manager who may change the file opens the lock of a colleague: who
        locked it can be away, or gone."""
        others = self.browse()
        if not self.env.su and self._pan_decides_access():
            who = (self.env["res.users"], self.env.user)
            others = self.filtered(lambda f: f.sudo().locked_by not in who)
        if others:
            others.check_access("read")
            may_change = self._get_permission_domain("in", [True], "write")
            allowed = (
                self.sudo()
                .with_context(active_test=False)
                .search(Domain("id", "in", others.ids) & Domain(may_change))
            )
            if others - allowed.sudo(False):
                raise AccessError(
                    self.env._("You do not have the right to change this file.")
                )
            allowed.write({"locked_by": False})
        return super(DmsFile, self - others).unlock() if self - others else None

    def _pan_check_destination(self):
        """Moving a file takes the right to add files where it goes to. dms
        asks only for write access to the file."""
        if self.env.su:
            return
        self.flush_recordset(["directory_id"])
        may_add = super()._get_permission_domain("in", [True], "create")
        allowed = (
            self.sudo()
            .with_context(active_test=False)
            .search(Domain("id", "in", self.ids) & Domain(may_add))
        )
        if self - allowed.sudo(False):
            raise AccessError(
                self.env._("You do not have the right to add files to this folder.")
            )

    def _pan_share_attachment(self, attachment_id, field=None, record=None):
        """The id of a second attachment on the bytes of this one: for `field` of
        this file, or an ordinary attachment of `record` (model, id). Never open
        to everyone, also when this one is: a file is as open as its folder."""
        res_model, res_id = record or (self._name, self.id)
        columns = ", ".join(
            f'"{name}"'
            for name, stored in self.env["ir.attachment"]._fields.items()
            if stored.store and stored.column_type and name not in NOT_SHARED
        )
        self.env.cr.execute(
            f"""
            INSERT INTO ir_attachment (res_model, res_id, res_field, public, {columns})
            SELECT %s, %s, %s, false, {columns} FROM ir_attachment WHERE id = %s
            RETURNING id
            """,
            [res_model, res_id, field, attachment_id],
        )
        return self.env.cr.fetchone()[0]

    def _pan_is_of_record(self, folder=None):
        """Whether the attachment is one of the record this folder is about.
        If not, the file only points at it (a bill's PDF)."""
        folder = (folder or self.directory_id).sudo()
        attachment = self.sudo().attachment_id
        return bool(
            attachment
            and folder.storage_id.save_type == "attachment"
            and folder.res_id
            and attachment.res_model == folder.res_model
            and attachment.res_id == folder.res_id
        )

    def _pan_own_attachment(self):
        """Where the content is that was written to this file itself."""
        self.ensure_one()
        return (
            self.env["ir.attachment"]
            .sudo()
            .search(
                [
                    ("res_model", "=", self._name),
                    ("res_id", "=", self.id),
                    ("res_field", "=", "content_file"),
                ],
                limit=1,
            )
        )

    def _pan_has_own_content(self):
        """Not only that of the attachment it was made of."""
        self.ensure_one()
        return not self._pan_is_of_record() and bool(
            self._pan_own_attachment()
            or self.sudo().with_context(bin_size=True).content_binary
        )

    def _pan_own_content(self):
        """Stop pointing at the attachment: the same bytes, of this file. In the
        folder of a record that is an attachment of that record."""
        for dms_file in self.sudo().filtered("attachment_id"):
            dms_file.flush_recordset()
            folder, attachment = dms_file.directory_id, dms_file.attachment_id
            attachment.flush_recordset()
            if folder.storage_id.save_type == "attachment":
                own = dms_file._pan_share_attachment(
                    attachment.id, record=(folder.res_model, folder.res_id)
                )
            else:
                dms_file._pan_share_attachment(attachment.id, "content_file")
                own = False
            dms_file.invalidate_recordset(["content_file", "content"])
            dms_file._pan_echo({"attachment_id": own})

    def _inverse_content(self):
        """The content is written; its size and checksum follow from it."""
        self = self.with_context(bin_size=False, pan_by_user=not self.env.su).sudo()
        return super(DmsFile, self)._inverse_content()

    def _update_content_vals(self, vals, binary):
        """New content of a file that is a record's attachment is new content
        of that attachment: the chatter shows the same file. Written by the
        user, so the app of the record can refuse it: the report a customer
        signed stays as it is."""
        vals = super()._update_content_vals(vals, binary)
        if self._pan_is_of_record():
            attachment = self.sudo().attachment_id.with_context(dms_file=True)
            attachment.sudo(not self.env.context.get("pan_by_user")).raw = binary
            vals["content_file"] = False
        return vals

    def copy_data(self, default=None):
        """A copy has its own content, also when the file is an attachment, and
        a name no other has, also when a whole folder is copied."""
        vals_list = super().copy_data(default)
        taken = {}
        for dms_file, vals in zip(self, vals_list, strict=True):
            folder = dms_file.sudo().directory_id
            folder = folder.browse(vals.get("directory_id") or folder.id)
            if folder not in taken:
                # A file that is copied with its folder goes into a new one.
                along = self.env.context.get("pan_copied_along")
                taken[folder] = set(() if along else folder.file_ids.mapped("name"))
            vals["name"] = numbered_name(dms_file.name, taken[folder])
            taken[folder].add(vals["name"])
            vals.pop("locked_by", None)
            if "attachment_id" not in (default or {}):
                vals.pop("attachment_id", None)
                vals["content"] = dms_file.with_context(bin_size=False).content
        return vals_list

    def _pan_adopt_preview(self, attachment_id):
        """Make a small picture that is there already the preview of this file.
        For a migration, as superuser."""
        self.ensure_one()
        self.flush_recordset()  # else dms makes its own preview over this one
        self.env.cr.execute(
            """
            UPDATE ir_attachment SET res_model = 'dms.file', res_id = %s,
                   res_field = 'image_1920', public = false
            WHERE id = %s
            """,
            [self.id, attachment_id],
        )
        for size in ("image_128", "image_256", "image_512", "image_1024"):
            self._pan_share_attachment(attachment_id, size)
        self.env["ir.attachment"].browse(attachment_id).invalidate_recordset()
        self.invalidate_recordset()

    def _pan_adopt_attachment(self, attachment_id, from_models=()):
        """Make an attachment that is there already the content of this file,
        without reading or copying it. For a migration, as superuser.

        One that belongs to no record, or to a record of `from_models`, becomes
        the file's own content. One that belongs to another record (a bill)
        stays there, and the file points at it. One that is another file's
        content by now is shared: a second attachment on the same stored bytes.
        """
        self.ensure_one()
        cr = self.env.cr
        self.flush_recordset()
        cr.execute(
            """
            SELECT 1 FROM ir_attachment WHERE id = %s AND res_model = 'dms.file'
                                          AND res_field = 'content_file'
            """,
            [attachment_id],
        )
        if cr.fetchone():
            attachment_id = self._pan_share_attachment(attachment_id, "content_file")
        cr.execute(
            """
            UPDATE ir_attachment SET res_model = 'dms.file', res_id = %s,
                   res_field = 'content_file', public = false
            WHERE id = %s AND (res_model IS NULL OR coalesce(res_id, 0) = 0
                               OR res_model = ANY(%s)
                               OR (res_model = 'dms.file' AND res_id = %s))
            """,
            [self.id, attachment_id, list(from_models), self.id],
        )
        own = bool(cr.rowcount)
        cr.execute(
            "SELECT mimetype, file_size, checksum FROM ir_attachment WHERE id = %s",
            [attachment_id],
        )
        mimetype, size, checksum = cr.fetchone()
        save_types = self.env["dms.storage"]._fields["save_type"]
        label = dict(save_types._description_selection(self.env))[
            "file" if own else "attachment"
        ]
        cr.execute(
            """
            UPDATE dms_file SET attachment_id = %s, mimetype = %s, size = %s,
                   checksum = %s, extension = %s, human_size = %s, migration = %s,
                   require_migration = false
            WHERE id = %s
            """,
            [
                None if own else attachment_id,
                mimetype,
                size or 0,
                checksum,
                guess_extension(self.name, mimetype),
                human_size(size or 0),
                label,
                self.id,
            ],
        )
        self.invalidate_recordset()

    @api.depends("attachment_id")
    def _compute_migration(self):
        """A file that is a record's attachment is where it should be."""
        linked = self.filtered("attachment_id")
        linked.migration = self.env._("Attachment")
        linked.require_migration = False
        return super(DmsFile, self - linked)._compute_migration()

    # -- thumbnails --------------------------------------------------------

    def _compute_image_1920(self):
        """A picture Odoo cannot read, or a very large one, is still a file. It
        gets an icon, and the mail or message it came with arrives."""
        for one in self:
            try:
                super(DmsFile, one)._compute_image_1920()
            except UserError:
                one.image_1920 = False

    def _get_icon_placeholder_name(self):
        """Without an extension dms makes the address of the folder of its icons."""
        return super()._get_icon_placeholder_name() or "file_unknown.svg"

    # -- what dms does not take ------------------------------------------

    @api.model
    def _get_binary_max_size(self):
        name = "dms.binary_max_size"
        try:
            return super()._get_binary_max_size()
        except ValueError:
            _logger.warning(
                "Documents Pro: the setting %s is not a whole number of MB: %r. "
                "25 is used.",
                name,
                self.env["ir.config_parameter"].sudo().get_param(name),
            )
            return 25

    @api.model
    def _pan_not_taken(self, name, size, mimetype=None, content=None):
        """Why dms refuses a file like this one, or None. For a note: see below."""
        limit = self._get_binary_max_size()
        if limit > 0 and size > limit * 1024 * 1024:
            return office(self.env)._("larger than %s MB", limit)
        extension = guess_extension(name, mimetype, content)
        if extension and extension in self._get_forbidden_extensions():
            return office(self.env)._("this type of file is not allowed")
        return None

    @api.model
    def _pan_log_left_out(self, record, left):
        """Say on the record which files, [(name, why)], are not in Documents."""
        if left and hasattr(record, "_message_log"):
            record = record.sudo()
            words = office(self.env)
            for name, why in left:
                record._message_log(
                    body=words._(
                        "Not in Documents: %(name)s (%(why)s).", name=name, why=why
                    )
                )

    @api.constrains("storage_id", "res_model", "res_id")
    def _check_storage_id_attachment_res_model(self):
        """dms speaks of a model and a record, to who only chose Customers."""
        for folder in self.directory_id:
            if folder.storage_id.save_type == "attachment" and not folder.res_id:
                raise ValidationError(
                    self.env._(
                        "Choose the folder of one customer, project or order: files "
                        "go in there."
                    )
                )
        return super()._check_storage_id_attachment_res_model()

    # -- names -----------------------------------------------------------

    @api.model
    def _pan_free_names(self, vals_list):
        """Names dms accepts and that are free: a second image.png becomes
        image(1).png. For files that come with a name nobody chose here."""
        clean = self.env["pan.documents.setup"]._pan_clean_name
        default = self.default_get(["directory_id"]).get("directory_id")
        taken, out = {}, []
        for vals in vals_list:
            folder_id = vals.get("directory_id", default)
            if folder_id not in taken:
                self.flush_model(["name", "directory_id", "active"])
                self.env.cr.execute(
                    "SELECT name FROM dms_file WHERE directory_id = %s AND active",
                    [folder_id or None],
                )
                taken[folder_id] = {name for (name,) in self.env.cr.fetchall()}
                if folder_id and self.env.context.get("pan_upload"):
                    taken[folder_id] |= self._pan_names_just_added(folder_id)
            name = numbered_name(clean(vals.get("name"), "file"), taken[folder_id])
            taken[folder_id].add(name)
            out.append(dict(vals, name=name))
        return out

    @api.model
    def _pan_names_just_added(self, folder_id):
        """The names in a folder now. Uploads into it wait for each other, and
        this transaction does not see what one that was busy has added since. So
        the names are read in a transaction that starts after the wait."""
        lock = "SELECT pg_advisory_xact_lock(hashtext('pan_documents.upload'), %s)"
        self.env.cr.execute(lock, [folder_id])
        with self.env.registry.cursor() as cr:
            cr.execute(
                "SELECT name FROM dms_file WHERE directory_id = %s AND active",
                [folder_id],
            )
            return {name for (name,) in cr.fetchall()}

    @api.constrains("name", "directory_id")
    def _check_name(self):
        """dms's rule, asked of the database: dms reads every file of the
        folder for each file, which makes a large folder very slow."""
        for dms_file in self:
            if not check_name(dms_file.name):
                raise ValidationError(self.env._("The file name is invalid."))
        self.flush_recordset(["name", "directory_id", "active"])
        self.env.cr.execute(
            """
            SELECT DISTINCT f.name FROM dms_file f JOIN dms_file other
              ON other.directory_id = f.directory_id AND other.name = f.name
             AND other.id != f.id AND other.active
            WHERE f.id = ANY(%s) AND f.active ORDER BY f.name LIMIT 5
            """,
            [self.ids],
        )
        twice = [name for (name,) in self.env.cr.fetchall()]
        if twice:
            raise ValidationError(
                self.env._(
                    "A file with the same name already exists in this directory: %s",
                    ", ".join(twice),
                )
            )

    @api.model_create_multi
    def create(self, vals_list):
        self._pan_check_new(vals_list)
        self._pan_check_lock(vals_list)
        if self.env.context.get("pan_free_names"):
            self = self.with_context(pan_free_names=False)
            vals_list = self._pan_free_names(vals_list)
        # A default counts as well: everyone can set their own.
        default = self.default_get(["attachment_id"])
        self._pan_check_attachment([dict(default, **vals) for vals in vals_list])
        # A link in a record's folder is no attachment of that record: naming
        # the attachment, none, keeps dms from making an empty one.
        vals_list = [
            dict({"attachment_id": False}, **vals)
            if vals.get("pan_url") and not vals.get("content")
            else vals
            for vals in vals_list
        ]
        files = super().create(vals_list)
        files._pan_size_from_attachment()
        files._pan_upload()
        return files

    def _pan_moved(self, before):
        """Tell the providers a file changed folder.

        Same provider: `_move`. Another provider, or none on one side: the
        old one deletes, the new one uploads, so no file stays behind at a
        provider that no longer holds its folder.
        """
        for dms_file in self:
            old_provider, old_directory = before[dms_file.id]
            if old_directory == dms_file.directory_id:
                continue
            new_provider = dms_file._pan_provider_name()
            if old_provider and old_provider == new_provider:
                dms_file._pan_call(new_provider, "_move", old_directory)
                continue
            if old_provider:
                ok, _result = dms_file._pan_call(old_provider, "_delete")
                if ok:
                    dms_file._pan_echo({"pan_remote_ref": False})
            if new_provider:
                ok, ref = dms_file._pan_call(new_provider, "_upload")
                if ok and ref:
                    dms_file._pan_echo({"pan_remote_ref": ref})

    def write(self, vals):
        self._pan_check_changed(vals)
        self._pan_check_lock([vals])
        closing = {"directory_id", "pan_access_group_ids", "pan_company_id"}
        with self._pan_ends_links(closing & set(vals)):
            return self._pan_write(vals)

    def _pan_write(self, vals):
        self._pan_check_attachment([vals])
        if self.env.context.get("pan_provider_echo"):
            return super().write(vals)
        if vals.get("active") and "name" not in vals:
            self._pan_restore_names()
        old_names = {f.id: f.name for f in self} if "name" in vals else {}
        before = {}
        if "directory_id" in vals:
            before = {
                f.id: (f._pan_provider_name(), f.sudo().directory_id) for f in self
            }
        of_record = self.browse()
        after = {}
        if before:
            if "pan_company_id" not in vals:
                after = self._pan_companies_after_records()
            of_record = self.filtered(lambda f: f._pan_is_of_record())
        res = super().write(vals)
        if before:
            self._pan_check_destination()
            self._pan_follow_company(after)
            # The record keeps its attachment and loses it one day; what was
            # moved out of its folder stays.
            of_record.filtered(lambda f: not f._pan_is_of_record())._pan_own_content()
            self._pan_moved(before)
        if CONTENT_FIELDS & set(vals):
            self._pan_upload()
        if old_names:
            for name, files in self._pan_by_provider().items():
                for dms_file in files:
                    if old_names[dms_file.id] != dms_file.name:
                        dms_file._pan_call(name, "_rename", old_names[dms_file.id])
        return res

    def _pan_restore_names(self):
        """A file that comes back next to a newer one of the same name, or
        together with another, gets a number."""
        there = self.sudo().with_context(active_test=True)
        taken = {}
        for dms_file in self.filtered(lambda f: not f.active):
            folder_id = dms_file.sudo().directory_id.id
            if folder_id not in taken:
                files = there.search([("directory_id", "=", folder_id)])
                taken[folder_id] = set(files.mapped("name"))
            name = numbered_name(dms_file.name, taken[folder_id])
            taken[folder_id].add(name)
            if name != dms_file.name:
                dms_file.name = name

    def unlink(self):
        # Refuse before the provider deletes anything it cannot undo.
        self.check_access("unlink")
        for name, files in self._pan_by_provider().items():
            for dms_file in files:
                dms_file._pan_call(name, "_delete")
        # The attachment goes with the file when it is one of the record whose
        # folder this is, unless another file shows it too. Any other file only
        # points at it (a bill's PDF).
        linked = self.sudo().filtered("attachment_id")
        elsewhere = (
            linked.with_context(active_test=False)
            .search(
                [
                    ("attachment_id", "in", linked.attachment_id.ids),
                    ("id", "not in", self.ids),
                ]
            )
            .attachment_id
            if linked
            else linked.attachment_id
        )
        pointers = linked.filtered(
            lambda f: not f._pan_is_of_record() or f.attachment_id in elsewhere
        )
        pointers._pan_echo({"attachment_id": False})
        return super().unlink()
