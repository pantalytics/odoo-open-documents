# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models


class PanDocumentsApp(models.Model):
    _inherit = "pan.documents.app"

    @api.model
    def _pan_known(self):
        """A folder per journal. The files stay those of the bill, the invoice or
        the statement, and open for who may read that."""
        known = super()._pan_known()
        known["account.journal"] = {
            "label": self.env._("Accounting"),
            "folder": self.env._("Finance"),
            "sequence": 10,
            "names": {"name"},
            "named": "name",
            "into": {
                "account.move": "journal_id",
                "account.bank.statement": "journal_id",
            },
            # What was sent to the customer is kept in a field, not in the chatter.
            "res_fields": {
                "account.move": ("invoice_pdf_report_file", "ubl_cii_xml_file")
            },
            # Salespeople can read journals; what was put on one is not for them.
            "own_groups": "account.group_account_invoice,"
            "account.group_account_readonly",
            "into_forms": {"account.move": "account.view_move_form"},
            "default": True,
        }
        return known

    @api.model
    def _pan_wants(self, app_model, records):
        if app_model == "account.journal":
            return records.filtered(lambda journal: not journal.pan_not_in_documents)
        return super()._pan_wants(app_model, records)

    @api.model
    def _pan_tags(self, app_model, record):
        tags = super()._pan_tags(app_model, record)
        if app_model == "account.journal":
            tags = {*tags, *record.sudo().pan_document_tag_ids.ids}
        return list(tags)
