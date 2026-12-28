# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re

import polib

from odoo.tests import TransactionCase, tagged
from odoo.tools import file_path
from odoo.tools.translate import TranslationModuleReader

from .test_dutch import of_others

MODULES = ("pan_documents", "pan_documents_account", "pan_documents_sign")


def placeholders(text):
    return sorted(re.findall(r"%\(\w+\)s|%s|\{\{.*?\}\}|t-out=\"[^\"]*\"", text))


@tagged("post_install", "-at_install")
class TestDutchComplete(TransactionCase):
    """Whether everything our modules say is in their Dutch files."""

    def files(self):
        installed = self.env["ir.module.module"]._installed()
        for module in MODULES:
            if module in installed:
                with self.subTest(module):
                    folder = f"{module}/i18n/"
                    pot = polib.pofile(file_path(f"{folder}{module}.pot"))
                    yield module, polib.pofile(file_path(f"{folder}nl.po")), pot

    def test_every_string_has_dutch(self):
        """A new label, error or mail without Dutch stops here. Add it to both files."""
        for module, dutch, _pot in self.files():
            known = {e.msgid for e in dutch.translated_entries() if not e.obsolete}
            said = TranslationModuleReader(self.env.cr, modules=[module])
            said = {row[4] for row in said if not of_others(row[2], row[3])}
            self.assertFalse(said - known)

    def test_odoo_reads_our_dutch(self):
        """Odoo drops an entry that is not in the pot, and one of code without its kind."""
        for _module, dutch, pot in self.files():
            known = {entry.msgid for entry in pot}
            self.assertFalse({e.msgid for e in dutch if not e.obsolete} - known)
            for entry in dutch:
                self.assertEqual(
                    placeholders(entry.msgid), placeholders(entry.msgstr), entry.msgid
                )
                for place, _line in entry.occurrences:
                    if place.startswith("code:"):
                        kind = "python" if ".py" in place else "javascript"
                        self.assertIn(f"odoo-{kind}", entry.comment, entry.msgid)
