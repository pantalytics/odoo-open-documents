# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.addons.dms.tools.file import check_name
from odoo.addons.mail.tools.alias_error import AliasError
from odoo.exceptions import ValidationError


class DmsDirectory(models.Model):
    _inherit = "dms.directory"

    # Each new folder searches on these: the sibling check on complete_name,
    # its mail alias on alias_id. Without an index each read every folder.
    # (`name` has one from dms.)
    complete_name = fields.Char(index=True)
    alias_id = fields.Many2one(index=True)

    pan_role = fields.Selection(
        [
            ("company", "Company"),
            ("inbox", "Inbox"),
            ("purchases", "Purchases"),
            ("customers", "Customers"),
            ("projects", "Projects"),
            ("sales", "Sales"),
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
        share a parent, so equal display names are equal complete names,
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
                    ("complete_name", "=", record.complete_name),
                    ("id", "!=", record.id),
                ],
                limit=1,
            ):
                raise ValidationError(
                    self.env._("A directory with the same name already exists.")
                )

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
        author = self.env["res.partner"].browse(message_dict.get("author_id"))
        if not author.sudo().user_ids.filtered(lambda u: not u.share):
            return AliasError(
                "error_pan_documents_colleagues",
                self.env._("restricted to colleagues"),
            )
        return False
