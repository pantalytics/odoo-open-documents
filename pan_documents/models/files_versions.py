# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""New content of a file keeps the content it had, as a version of that file.

A version shares the stored bytes; nothing is read or copied. Who can open the file
can open its versions, and who may change the file may restore and delete them."""

import base64

from odoo import api, fields, models
from odoo.exceptions import AccessError
from odoo.fields import Domain
from odoo.tools import human_size

from .files_settings import VERSIONS, whole_number


class PanDocumentsVersion(models.Model):
    _name = "pan.documents.version"
    _description = "Earlier version of a file"
    _order = "id desc"

    file_id = fields.Many2one(
        "dms.file", string="File", required=True, index=True, ondelete="cascade"
    )
    name = fields.Char(required=True)
    content = fields.Binary(attachment=True)
    size = fields.Integer(string="Size in bytes")
    human_size = fields.Char(string="Size", compute="_compute_human_size")
    checksum = fields.Char()
    mimetype = fields.Char(string="Type")
    create_date = fields.Datetime(string="Replaced on")
    create_uid = fields.Many2one("res.users", string="Replaced by")
    author_id = fields.Many2one("res.users", string="Content by", readonly=True)
    can_change = fields.Boolean(compute="_compute_can_change")

    @api.depends("size")
    def _compute_human_size(self):
        for version in self:
            version.human_size = human_size(version.size)

    @api.depends_context("uid")
    def _compute_can_change(self):
        for version in self:
            version.can_change = version.file_id.has_access("write")

    # -- the access of the file --------------------------------------------

    @api.model
    def _search(self, domain, *args, **kwargs):
        if not self.env.su:
            # Not simply "any file": that says nothing about who can open it.
            files = Domain("file_id", "any", [("id", "!=", 0)])
            domain = Domain(domain) & files
        return super()._search(domain, *args, **kwargs)

    def _check_access(self, operation):
        result = super()._check_access(operation)
        if self.env.su or result:
            return result
        files = self.sudo().file_id.sudo(False)._filtered_access("read")
        closed = self.filtered(lambda v: v.sudo().file_id.sudo(False) not in files)
        if closed:
            return closed, lambda: AccessError(
                self.env._("You do not have the right to open this file.")
            )
        return result

    # -- actions -----------------------------------------------------------

    def _pan_check_change(self):
        self.check_access("read")
        self.file_id.check_access("write")

    def action_pan_restore(self):
        """This content again. What the file has now becomes a version."""
        self.ensure_one()
        self._pan_check_change()
        dms_file = self.file_id
        content = self.sudo().with_context(bin_size=False).content
        self.sudo().unlink()
        dms_file.with_context(pan_restoring=True).write({"content": content})
        return dms_file.action_pan_versions()

    def action_pan_delete(self):
        self._pan_check_change()
        dms_file = self.file_id[:1]
        self.sudo().unlink()
        return dms_file.action_pan_versions()

    def action_pan_download(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{self._name}/{self.id}/content?download=true",
            "target": "download",
        }


class DmsFile(models.Model):
    _inherit = "dms.file"

    pan_version_ids = fields.One2many(
        "pan.documents.version", "file_id", string="Versions", readonly=True
    )
    pan_version_count = fields.Integer(compute="_compute_pan_version_count")

    @api.depends("pan_version_ids")
    def _compute_pan_version_count(self):
        counts = dict(
            self.env["pan.documents.version"]
            .sudo()
            ._read_group([("file_id", "in", self.ids)], ["file_id"], ["__count"])
        )
        for dms_file in self:
            dms_file.pan_version_count = counts.get(dms_file._origin.sudo(), 0)

    @property
    def _pan_follow_fields(self):
        return super()._pan_follow_fields | {"pan_version_ids"}

    def _update_content_vals(self, vals, binary):
        self._pan_keep_version(binary)
        return super()._update_content_vals(vals, binary)

    def _pan_keep_version(self, binary):
        """What this file has now, before `binary` takes its place."""
        keep = whole_number(self.env, *VERSIONS)
        dms_file = self.sudo()
        # In the order dms reads: a file that was made of an attachment can have content
        # of its own since.
        stored = dms_file._pan_own_attachment()
        old = stored or dms_file.with_context(bin_size=False).content_binary
        if not old:
            old = stored = dms_file.attachment_id
        checksum = stored.checksum or (old and dms_file.checksum)
        if self.env.context.get("pan_restoring"):
            keep = 1  # what a restore replaces is always kept
        if keep <= 0 or not old or checksum == self._get_checksum(binary):
            return
        Version = self.env["pan.documents.version"].sudo()
        last = Version.search([("file_id", "=", self.id)], limit=1)
        version = Version.create(
            {
                "file_id": self.id,
                "name": dms_file.name,
                "size": stored.file_size if stored else len(old),
                "checksum": checksum,
                "mimetype": stored.mimetype or dms_file.mimetype,
                # Who replaced the one before put this here.
                "author_id": (last or dms_file).create_uid.id,
            }
        )
        if stored:
            stored.flush_recordset()
            self._pan_share_attachment(
                stored.id, "content", (Version._name, version.id)
            )
            version.invalidate_recordset(["content"])
        else:
            version.content = base64.b64encode(old)
        self.invalidate_recordset(["pan_version_ids", "pan_version_count"])

    def write(self, vals):
        """The oldest versions go when all is written, not before: a delete makes
        Odoo forget the new content while dms is still storing it."""
        res = super().write(vals)
        if "content" in vals:
            self._pan_drop_versions()
        return res

    def _pan_drop_versions(self):
        keep = whole_number(self.env, *VERSIONS)
        if keep <= 0:
            return
        Version = self.env["pan.documents.version"].sudo()
        gone = Version
        for dms_file in self:
            versions = Version.search([("file_id", "=", dms_file.id)])
            kept, over = versions[:keep], versions[keep:]
            if all(one.author_id == self.env.user for one in kept):
                # By saving often enough nobody pushes out what a colleague made.
                theirs = over.filtered(lambda one: one.author_id != self.env.user)
                over -= theirs[:1]
            gone |= over
        gone.unlink()

    def action_pan_versions(self):
        self.ensure_one()
        original = self.sudo().pan_shortcut_id.sudo(self.env.su) or self
        original.check_access("read")
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Versions of %s", original.name),
            "res_model": "dms.file",
            "res_id": original.id,
            "views": [
                (self.env.ref("pan_documents.view_dms_file_versions").id, "form")
            ],
            "target": "new",
        }

    def unlink(self):
        """Their stored content goes along: the database would leave it."""
        self.check_access("unlink")
        self.sudo().pan_version_ids.unlink()
        return super().unlink()
