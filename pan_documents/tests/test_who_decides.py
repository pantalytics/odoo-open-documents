# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Only a manager of Documents says who opens a folder, whichever way it is
asked. After each way that is refused, the same people open the same file."""

import base64

from odoo.exceptions import AccessError, UserError
from odoo.fields import Command

from .common import DocumentsCase

DOC_USER = "base.group_user,dms.group_dms_user"
CONTENT = base64.b64encode(b"secret")


class TestWhoDecides(DocumentsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        new = cls.env["res.users"].browse()
        cls.maker = cls.user(cls, "wd_maker", DOC_USER)
        cls.colleague = cls.user(cls, "wd_colleague", DOC_USER)
        cls.manager = cls.user(
            cls, "wd_manager", "base.group_user,dms.group_dms_manager"
        )
        cls.employee = cls.user(cls, "wd_employee", "base.group_user")
        cls.portal = cls.user(cls, "wd_portal", "base.group_portal")
        cls.people = (
            new | cls.maker | cls.colleague | cls.employee | cls.portal | cls.manager
        )
        cls.Group = cls.env["dms.access.group"]
        cls.root = cls.folder(cls, "company")
        cls.purchases = cls.folder(cls, "purchases")
        cls.inbox = cls.folder(cls, "inbox")
        cls.wide = {
            "perm_create": True,
            "perm_write": True,
            "perm_unlink": True,
            "group_ids": [
                Command.set(
                    [
                        cls.env.ref("base.group_user").id,
                        cls.env.ref("base.group_portal").id,
                    ]
                )
            ],
        }
        # Any access group can be read, so any can be named.
        cls.everyone = cls.Group.create(dict(cls.wide, name="Everyone"))
        cls.file = cls.File.with_user(cls.colleague).create(
            {
                "name": "contract.txt",
                "directory_id": cls.purchases.id,
                "content": CONTENT,
            }
        )
        cls.env.flush_all()

    def rights(self, dms_file=None):
        self.env.flush_all()
        self.env.invalidate_all()
        dms_file = dms_file or self.file
        return {
            (user.login, operation)
            for user in self.people
            for operation in ("read", "write", "unlink")
            if dms_file.with_user(user).has_access(operation)
        }

    def refused(self, way, error=AccessError):
        before = self.rights()
        with self.assertRaises(error), self.env.cr.savepoint():
            way()
            self.env.flush_all()
        self.assertEqual(self.rights(), before)

    def as_maker(self, record):
        return record.with_user(self.maker)

    # -- the access group itself -------------------------------------------

    def test_group_create(self):
        Group = self.as_maker(self.Group)
        for values in (
            {},
            {"directory_ids": [Command.link(self.root.id)]},
            {"complete_directory_ids": [Command.link(self.root.id)]},
            {"parent_group_id": self.everyone.id},
        ):
            self.refused(lambda v=values: Group.create(dict(self.wide, name="M", **v)))

    def test_group_write_and_unlink(self):
        # Made by the maker in an earlier version, and in use.
        own = self.Group.create(
            {"name": "Own", "explicit_user_ids": [Command.set(self.maker.ids)]}
        )
        self.root.group_ids = [Command.link(own.id)]
        self.env.cr.execute(
            "UPDATE dms_access_group SET create_uid = %s WHERE id = %s",
            [self.maker.id, own.id],
        )
        self.env.invalidate_all()
        own = self.as_maker(own)
        self.refused(lambda: own.write(self.wide))
        self.refused(
            lambda: own.write({"directory_ids": [Command.link(self.inbox.id)]})
        )
        self.refused(lambda: own.copy())
        self.refused(lambda: own.unlink())

    # -- writing a folder --------------------------------------------------

    def test_folder_write(self):
        root = self.as_maker(self.root)
        for values in (
            {"group_ids": [Command.link(self.everyone.id)]},
            {"group_ids": [Command.set(self.everyone.ids)]},
            {"group_ids": [Command.clear()]},
            {"group_ids": [Command.create(dict(self.wide, name="M"))]},
            {
                "group_ids": [
                    Command.update(self.root.group_ids[0].id, {"perm_unlink": True})
                ]
            },
            {"complete_group_ids": [Command.link(self.everyone.id)]},
            {"inherit_group_ids": False},
            {"pan_role": "inbox"},
            {"res_model": "res.partner", "res_id": self.maker.partner_id.id},
        ):
            self.refused(lambda v=values: root.write(v))

    def test_through_a_folder_above(self):
        """Values for a folder that sits in another."""
        self.refused(
            lambda: self.as_maker(self.root).write(
                {
                    "child_directory_ids": [
                        Command.update(
                            self.purchases.id,
                            {"group_ids": [Command.link(self.everyone.id)]},
                        )
                    ]
                }
            )
        )

    def test_through_a_category(self):
        category = self.env["dms.category"].with_user(self.maker)
        values = {"group_ids": [Command.link(self.everyone.id)]}
        commands = [Command.update(self.root.id, values)]
        self.refused(lambda: category.create({"name": "c", "directory_ids": commands}))
        mine = category.create({"name": "mine"})
        self.refused(lambda: mine.write({"directory_ids": commands}))
        new = dict(values, name="New", parent_id=self.root.id)
        self.refused(lambda: mine.write({"directory_ids": [Command.create(new)]}))

    # -- making a folder ---------------------------------------------------

    def test_folder_create(self):
        Directory = self.as_maker(self.Directory)
        for values in (
            {"group_ids": [Command.link(self.everyone.id)]},
            {"group_ids": [Command.create(dict(self.wide, name="M"))]},
            {"complete_group_ids": [Command.set(self.everyone.ids)]},
            {"inherit_group_ids": False},
            {"pan_role": "customers"},
            # Creating goes on as superuser, so these would too.
            {"child_directory_ids": [Command.link(self.purchases.id)]},
            {"child_directory_ids": [Command.set(self.purchases.ids)]},
            {"file_ids": [Command.link(self.file.id)]},
            {"file_ids": [Command.update(self.file.id, {"name": "x"})]},
            {
                "child_directory_ids": [
                    Command.create(
                        {
                            "name": "Deeper",
                            "group_ids": [Command.link(self.everyone.id)],
                        }
                    )
                ]
            },
        ):
            values = dict(values, name="Own", parent_id=self.root.id)
            self.refused(lambda v=values: Directory.create(v))

    def test_folder_create_with_defaults(self):
        Directory = self.as_maker(self.Directory)
        for name, value in (
            ("group_ids", [Command.link(self.everyone.id)]),
            ("group_ids", self.everyone.ids),
            ("inherit_group_ids", False),
            ("child_directory_ids", [Command.link(self.purchases.id)]),
        ):
            context = {f"default_{name}": value}
            values = {"name": "Own", "parent_id": self.root.id}
            self.refused(
                lambda c=context, v=values: Directory.with_context(**c).create(v)
            )

    def test_folder_copy(self):
        folder = self.as_maker(self.purchases)
        link = [Command.link(self.everyone.id)]
        self.refused(lambda: folder.copy({"group_ids": link}))
        self.refused(lambda: folder.copy({"inherit_group_ids": False}))
        # A closed folder inside would come out open, or with rights of its own.
        self.Directory.create(
            {
                "name": "Closed",
                "parent_id": self.purchases.id,
                "inherit_group_ids": False,
                "group_ids": [Command.link(self.everyone.id)],
            }
        )
        self.refused(lambda: folder.copy())

    def test_file_create_brings_no_group(self):
        File = self.as_maker(self.File)
        values = {"name": "a", "directory_id": self.purchases.id, "content": CONTENT}
        new = Command.create(dict(self.wide, name="M"))
        self.refused(lambda: File.create(dict(values, pan_access_group_ids=[new])))

    def test_address_defaults(self):
        """A mail makes a folder as superuser, from the defaults of the
        address."""
        values = {
            "name": "Mailed",
            "parent_id": self.root.id,
            "group_ids": [Command.link(self.everyone.id)],
            "inherit_group_ids": False,
            "child_directory_ids": [Command.link(self.purchases.id)],
        }
        self.root.alias_process = "directory"
        message = {
            "subject": "Hello",
            "attachments": [],
            "author_id": self.maker.partner_id.id,
        }
        folder = self.Directory.message_new(message, custom_values=values)
        self.assertEqual(folder.parent_id, self.root)
        self.assertFalse(folder.group_ids)
        self.assertTrue(folder.inherit_group_ids)
        self.assertEqual(self.purchases.parent_id, self.root)

    # -- moving ------------------------------------------------------------

    def test_move_under_a_wider_folder(self):
        wider = self.Directory.create(
            {
                "name": "Wider",
                "parent_id": self.root.id,
                "group_ids": [Command.link(self.everyone.id)],
            }
        )
        folder = self.as_maker(self.purchases)
        self.refused(lambda: folder.write({"parent_id": wider.id}))
        self.refused(
            lambda: wider.with_user(self.maker).write(
                {"child_directory_ids": [Command.link(folder.id)]}
            )
        )
        # A manager may decide that.
        self.purchases.with_user(self.manager).parent_id = wider
        self.assertIn((self.employee.login, "read"), self.rights())

    # -- what goes on ------------------------------------------------------

    def test_daily_work(self):
        Directory = self.as_maker(self.Directory)
        # What the form sends for a folder nobody chose groups for.
        folder = Directory.create(
            {
                "name": "Ours",
                "parent_id": self.purchases.id,
                "group_ids": [],
                "inherit_group_ids": True,
                "tag_ids": [Command.set([])],
                "child_directory_ids": [Command.create({"name": "Deeper"})],
            }
        )
        self.assertEqual(folder.child_directory_ids.name, "Deeper")
        dms_file = self.as_maker(self.File).create(
            {"name": "a.txt", "directory_id": folder.id, "content": CONTENT}
        )
        self.assertEqual(self.rights(dms_file), self.rights())
        folder.write({"name": "Ours too", "group_ids": [], "inherit_group_ids": True})
        copied = folder.copy()
        self.assertEqual(len(copied.file_ids), 1)
        self.assertEqual(len(copied.child_directory_ids), 1)
        folder.parent_id = self.inbox
        dms_file.pan_access_group_ids = [Command.set(self.everyone.ids)]
        dms_file.pan_access_group_ids = [Command.clear()]
        # The groups it has already are no change.
        self.as_maker(self.root).write(
            {"group_ids": [Command.set(self.root.group_ids.ids)]}
        )

    def test_a_manager_decides(self):
        group = self.Group.with_user(self.manager).create(
            {"name": "Managed", "perm_write": True, "perm_create": True}
        )
        self.env.flush_all()
        folder = self.Directory.with_user(self.manager).create(
            {
                "name": "By the manager",
                "parent_id": self.root.id,
                "inherit_group_ids": False,
                "group_ids": [Command.set(group.ids)],
            }
        )
        folder.inherit_group_ids = True
        group.write({"perm_unlink": True})
        folder.unlink()
        group.unlink()

    # -- deleting a group --------------------------------------------------

    def test_group_of_only_for(self):
        parent = self.Group.create({"name": "Above"})
        group = self.Group.create(
            {
                "name": "Buyers",
                "parent_group_id": parent.id,
                "explicit_user_ids": [Command.set(self.colleague.ids)],
            }
        )
        self.file.sudo().pan_access_group_ids = group
        self.assertNotIn((self.maker.login, "read"), self.rights())
        for one in (group, parent, group | parent):
            self.refused(lambda g=one: g.with_user(self.manager).unlink(), UserError)
        self.file.sudo().pan_access_group_ids = False
        parent.unlink()
        self.assertFalse(group.exists())

    def test_group_of_only_for_in_the_database(self):
        self.env.cr.execute(
            """
            SELECT confdeltype FROM pg_constraint
            WHERE conrelid = 'pan_dms_file_access_group_rel'::regclass
              AND confrelid = 'dms_access_group'::regclass
            """
        )
        self.assertEqual(self.env.cr.fetchall(), [("r",)])
