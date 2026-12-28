# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models


class AccountJournal(models.Model):
    _inherit = "account.journal"

    # Stored the other way round: empty for the journals that are there.
    pan_not_in_documents = fields.Boolean(prefetch=False)
    pan_in_documents = fields.Boolean(
        string="Files in Documents",
        compute="_compute_pan_in_documents",
        inverse="_inverse_pan_in_documents",
        help="The files of the entries in this journal are in Documents, when "
        "Accounting is on in File Centralization.",
    )
    pan_document_tag_ids = fields.Many2many(
        "dms.tag",
        "account_journal_dms_tag_rel",
        string="Document Tags",
        groups="account.group_account_manager,dms.group_dms_manager",
    )

    @api.depends("pan_not_in_documents")
    def _compute_pan_in_documents(self):
        for journal in self:
            journal.pan_in_documents = not journal.pan_not_in_documents

    def _inverse_pan_in_documents(self):
        for journal in self:
            journal.pan_not_in_documents = not journal.pan_in_documents
