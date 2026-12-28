# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models
from odoo.exceptions import UserError


class DmsFile(models.Model):
    _inherit = "dms.file"

    def action_pan_create_move(self, move_type):
        """A bill or invoice from each file, the way Accounting makes one from an
        upload: an e-invoice is read, and a module that recognises text does so."""
        self.check_access("read")
        Move = self.env["account.move"]
        Move.check_access("create")
        if self.filtered("pan_url"):
            raise UserError(self.env._("A link has no content for a bill or invoice."))
        for one in self.sudo():
            about = one.pan_record_ref
            if about and about._name == "account.move" and about.exists():
                if not about.sudo(False).has_access("read"):
                    raise UserError(
                        self.env._("%s belongs to an entry already.", one.name)
                    )
                raise UserError(
                    self.env._(
                        "%(file)s belongs to %(entry)s already.",
                        file=one.name,
                        entry=about.display_name,
                    )
                )
        company = self.pan_company_id if len(self.pan_company_id) == 1 else False
        Journal = self.env["account.journal"].with_context(
            default_move_type=move_type, default_journal_id=False
        )
        if company and company in self.env.companies:
            Journal = Journal.with_company(company)
        moves = Move
        for one in self:
            attachment = one._pan_copies_for()
            made = Journal._create_document_from_attachment(attachment.ids)
            for move in made.filtered(
                lambda m: not m.message_main_attachment_id and m.id == made[:1].id
            ):
                move._message_set_main_attachment_id(attachment, force=True)
            if one.pan_partner_id and len(made) == 1 and not made.partner_id:
                made.partner_id = one.pan_partner_id
            one._pan_link_to(made[:1])
            moves |= made
        return self._pan_opens(moves)
