# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""A share never opens the file of a bill for who may not read the bill."""

from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import tagged

from .test_account import TestAccount as AccountCase


@tagged("post_install", "-at_install")
class TestShareBill(AccountCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager = cls.new_user("documents_manager", "dms.group_dms_manager")

    def closed_for(self, user, dms_file):
        mine = dms_file.with_user(user)
        self.env.flush_all()
        self.env.invalidate_all()
        for operation in ("read", "write"):
            self.assertFalse(mine.has_access(operation), operation)
        self.assertFalse(mine.search([("id", "=", dms_file.id)]))
        with self.assertRaises(AccessError):
            mine.read(["name", "content"])
        with self.assertRaises(AccessError):
            mine.pan_zip_check(mine.ids)
        with self.assertRaises(AccessError):
            mine._pan_zip_entries()

    def test_neither_can_be_shared(self):
        dms_file = self.file_of(self.attach(self.bill))
        for target in (dms_file, dms_file.directory_id, self.app.directory_id):
            for user in (self.biller, self.manager):
                target = target.with_user(user)
                with self.assertRaises(UserError):
                    target._pan_share_with(self.clerk.partner_id, "view")
                with self.assertRaises(UserError):
                    target._pan_set_general(internal="view", link=True)
        self.closed_for(self.clerk, dms_file)

    def test_a_row_that_is_there_opens_nothing(self):
        """Whatever wrote it: an import, or a share from before the folder was one
        of records."""
        dms_file = self.file_of(self.attach(self.bill))
        folder = dms_file.directory_id
        share = {"partner_id": self.clerk.partner_id.id, "role": "edit"}
        self.env.cr.executemany(
            """INSERT INTO pan_documents_access (directory_id, file_id, partner_id, role)
               VALUES (%s, %s, %s, %s)""",
            [
                (folder.id, None, share["partner_id"], "edit"),
                (self.app.directory_id.id, None, share["partner_id"], "edit"),
                (None, dms_file.id, share["partner_id"], "edit"),
            ],
        )
        for table, one in (("dms_directory", folder), ("dms_file", dms_file)):
            self.env.cr.execute(
                f"UPDATE {table} SET pan_internal_access = 'edit', "  # noqa: S608
                "access_token = 'bill' WHERE id = %s",
                [one.id],
            )
        self.env.invalidate_all()
        self.closed_for(self.clerk, dms_file)
        self.assertFalse(dms_file.with_user(self.clerk).check_access_token("bill"))
        entries = dms_file.with_user(self.biller)._pan_zip_entries()
        self.assertEqual([one for _path, one in entries], [dms_file])

    def test_the_company_folder_for_everybody(self):
        dms_file = self.file_of(self.attach(self.bill))
        own = self.own_file("open.txt", b"x")
        folder = self.company_folder.with_user(self.manager)
        folder._pan_set_general(internal="edit", link=True, upload=False)
        folder._pan_share_with(self.clerk.partner_id, "edit", notify=False)
        self.closed_for(self.clerk, dms_file)
        self.assertTrue(own.with_user(self.clerk).has_access("write"))
        # The bill's file in there, as something that follows the bill still.
        self.env.cr.execute(
            "UPDATE dms_file SET directory_id = %s WHERE id = %s",
            [folder.id, dms_file.id],
        )
        self.env.invalidate_all()
        by_group = folder.sudo().complete_group_ids.mapped("users")
        if self.clerk not in by_group:
            self.closed_for(self.clerk, dms_file)

    def test_moved_out_it_is_a_file_of_its_own(self):
        dms_file = self.file_of(self.attach(self.bill))
        closed = (
            self.env["dms.directory"]
            .sudo()
            .create(
                {
                    "name": "Closed",
                    "parent_id": self.company_folder.id,
                    "inherit_group_ids": False,
                    "group_ids": [Command.clear()],
                }
            )
        )
        dms_file.sudo().directory_id = closed
        self.assertFalse(dms_file.pan_of_model)
        self.closed_for(self.clerk, dms_file)
        dms_file.sudo()._pan_share_with(self.clerk.partner_id, "view", notify=False)
        self.assertTrue(dms_file.with_user(self.clerk).has_access("read"))
