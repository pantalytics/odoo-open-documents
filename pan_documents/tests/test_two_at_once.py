# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Two people at the same time: a second connection next to the first."""

from psycopg2.errors import LockNotAvailable

from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger


@tagged("post_install", "-at_install")
class TestTwoAtOnce(TransactionCase):
    def setUp(self):
        super().setUp()
        # In the database already, so the other connection sees it.
        self.partner = self.env.ref("base.partner_root").with_context(active_test=False)

    def waits_for(self, way):
        """Whether someone else has to wait for this one after `way`."""
        ours, theirs = self.registry.cursor(), self.registry.cursor()
        try:
            ours.execute("SET LOCAL lock_timeout = '5s'")
            way(self.partner.with_env(self.partner.env(cr=ours)))
            theirs.execute("SET LOCAL lock_timeout = '200ms'")
            with mute_logger("odoo.sql_db"):
                other = self.partner.with_env(self.partner.env(cr=theirs))
                other.env["pan.documents.setup"]._pan_one_at_a_time(other)
        except LockNotAvailable:
            return True
        finally:
            for cr in (ours, theirs):
                cr.rollback()
                cr.close()
        return False

    def test_nobody_else(self):
        self.assertFalse(self.waits_for(lambda partner: None))

    def test_the_documents_button(self):
        self.assertTrue(self.waits_for(lambda partner: partner.action_pan_documents()))

    def test_the_first_attachment(self):
        self.assertTrue(
            self.waits_for(
                lambda partner: partner.env["ir.attachment"].create(
                    {
                        "name": "first.txt",
                        "raw": b"x",
                        "res_model": "res.partner",
                        "res_id": partner.id,
                    }
                )
            )
        )

    def test_uploads_by_link_are_counted_one_at_a_time(self):
        """The second waits, and then starts again: it saw the count of before."""
        folder = self.env["dms.directory"].search([("pan_role", "=", "company")])
        ours, theirs = self.registry.cursor(), self.registry.cursor()
        try:
            folder.with_env(folder.env(cr=ours))._pan_upload_room()
            theirs.execute("SET LOCAL lock_timeout = '200ms'")
            with mute_logger("odoo.sql_db"), self.assertRaises(LockNotAvailable):
                folder.with_env(folder.env(cr=theirs))._pan_upload_room()
        finally:
            for cr in (ours, theirs):
                cr.rollback()
                cr.close()
