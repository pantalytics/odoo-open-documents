# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError


class DmsAccessGroup(models.Model):
    _inherit = "dms.access.group"

    pan_role = fields.Selection(
        [("user", "Documents user"), ("manager", "Documents manager")],
        string="Documents Pro role",
        readonly=True,
        copy=False,
        help="Set on the two groups Documents Pro made, so it finds them again.",
    )

    # As every other relation on this model.
    directory_ids = fields.Many2many(bypass_search_access=False)
    complete_directory_ids = fields.Many2many(bypass_search_access=False)
    users = fields.Many2many(bypass_search_access=False)

    @api.depends("group_ids.all_user_ids")
    def _compute_users(self):
        """The people of a user group are also those who have it through another.

        dms takes only who was given the group itself. An administrator is an
        internal user by implication, so a folder for internal users was closed
        to administrators.
        """
        res = super()._compute_users()
        for group in self:
            users = group.users | group.group_ids.all_user_ids
            group.update({"users": users, "count_users": len(users)})
        return res

    def _check_access(self, operation):
        """An access group says who opens which folder: a manager decides that."""
        if operation != "read" and not self.env["dms.directory"]._pan_decides_access():
            return self, lambda: AccessError(
                self.env._(
                    "Access groups are for managers of Documents. Ask one of them."
                )
            )
        return super()._check_access(operation)

    def unlink(self):
        """The folders it opened close for its people."""
        below = self.sudo().search([("id", "child_of", self.ids)])
        with below.directory_ids._pan_ends_links():
            return super().unlink()

    @api.ondelete(at_uninstall=False)
    def _unlink_except_only_for(self):
        """A file that is only for this group would be open to the whole folder."""
        groups = self.sudo().search([("id", "child_of", self.ids)])
        File = self.env["dms.file"].sudo().with_context(active_test=False)
        count = File.search_count([("pan_access_group_ids", "in", groups.ids)])
        if count:
            raise UserError(
                self.env._(
                    "%(count)s files are only for %(groups)s, or a group below it. "
                    "Choose who those files are for first (Only for on the file).",
                    count=count,
                    groups=", ".join(self.mapped("name")),
                )
            )
