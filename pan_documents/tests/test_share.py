# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""A file or folder that is shared with one person, and with every colleague."""

import base64
from datetime import timedelta

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import Form, HttpCase, new_test_user, tagged

from .common import DocumentsCase

CONTENT = base64.b64encode(b"plan")
USER = "base.group_user,dms.group_dms_user"
OPERATIONS = ("read", "write", "create", "unlink")


class ShareCase(DocumentsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        new = lambda login, groups=USER, **kw: new_test_user(  # noqa: E731
            cls.env, login=login, groups=groups, email=f"{login}@example.com", **kw
        )
        cls.editor = new("sh_editor")
        cls.viewer = new("sh_viewer")
        cls.other = new("sh_other")
        cls.plain = new("sh_plain", "base.group_user")  # no Documents app
        cls.portal = new("sh_portal", "base.group_portal")
        cls.manager = new("sh_manager", "base.group_user,dms.group_dms_manager")
        cls.guest = cls.env["res.partner"].create(
            {"name": "Guest", "email": "guest@example.com"}
        )
        cls.public = cls.env.ref("base.public_user")
        Group = cls.env["dms.access.group"]
        cls.edits = Group.create(
            {
                "name": "Edits",
                "explicit_user_ids": [Command.set(cls.editor.ids)],
                "perm_create": True,
                "perm_write": True,
                "perm_unlink": True,
            }
        )
        cls.views = Group.create(
            {"name": "Views", "explicit_user_ids": [Command.set(cls.viewer.ids)]}
        )
        cls.few = Group.create(
            {
                "name": "Few",
                "explicit_user_ids": [Command.set(cls.editor.ids)],
                "perm_write": True,
            }
        )
        cls.top = cls.closed("Team", cls.folder(cls, "company"), cls.edits | cls.views)
        cls.sub = cls.Directory.create({"name": "Sub", "parent_id": cls.top.id})
        cls.secret = cls.closed("Secret", cls.sub, cls.edits)
        cls.files = {
            folder: cls.File.create(
                {
                    "name": f"{folder.name}.txt",
                    "directory_id": folder.id,
                    "content": CONTENT,
                }
            )
            for folder in (cls.top, cls.sub, cls.secret)
        }
        cls.file = cls.files[cls.top]
        cls.env.flush_all()

    @classmethod
    def closed(cls, name, parent, groups):
        return cls.Directory.create(
            {
                "name": name,
                "parent_id": parent.id,
                "inherit_group_ids": False,
                "group_ids": [Command.set(groups.ids)],
            }
        )

    def share(self, target, who, role="view", until=False, by=None):
        partner = who if who._name == "res.partner" else who.partner_id
        Access = self.env["pan.documents.access"]
        row = Access.with_user(by or self.editor)._pan_give(
            target.with_user(by or self.editor), partner, role, until
        )
        self.env.invalidate_all()
        return row.sudo()

    def may(self, record, user):
        """What the user may do: by the rules, the check, a search and a read."""
        self.env.flush_all()
        self.env.invalidate_all()
        one = record.with_user(user)
        # To "create" a folder is asked of the folder it is in.
        asked = OPERATIONS
        if record._name == "dms.directory":
            asked = ("read", "write", "unlink")
        out = "".join(op[0] for op in asked if one.has_access(op))
        if user == self.public:  # the ACL of dms has nothing for them
            with self.assertRaises(AccessError):
                one.search([])
            return out
        found = bool(one.search([("id", "=", record.id)]))
        self.assertEqual(found, "r" in out, "search and check do not agree")
        self.assertEqual(one.permission_read, "r" in out)
        self.assertEqual(one.permission_write, "w" in out)
        if "r" in out:
            self.assertEqual(one.read(["name"])[0]["name"], record.sudo().name)
        else:
            with self.assertRaises(AccessError):
                one.read(["name"])
        return out


class TestSharePerson(ShareCase):
    def test_nobody_had_it_before(self):
        for user in (self.other, self.plain, self.portal, self.public):
            for one in (self.top, self.file):
                self.assertEqual(self.may(one, user), "")
        self.assertEqual(self.may(self.file, self.viewer), "r")
        self.assertEqual(self.may(self.file, self.editor), "rwcu")

    def test_a_file_for_a_viewer(self):
        for user in (self.other, self.plain, self.portal):
            self.share(self.file, user)
            self.assertEqual(self.may(self.file, user), "r")
            self.assertEqual(self.may(self.top, user), "")
            self.assertEqual(self.may(self.files[self.sub], user), "")
            content = self.file.with_user(user).content
            self.assertEqual(base64.b64decode(content), b"plan")
            with self.assertRaises(AccessError):
                self.file.with_user(user).write({"name": "mine.txt"})

    def test_a_file_for_an_editor(self):
        self.share(self.file, self.other, "edit")
        self.assertEqual(self.may(self.file, self.other), "rw")
        mine = self.file.with_user(self.other)
        mine.write({"content": base64.b64encode(b"better"), "name": "better.txt"})
        self.assertEqual(base64.b64decode(self.file.content), b"better")
        with self.assertRaises(AccessError):
            mine.unlink()

    def test_a_folder_down_to_one_with_its_own_groups(self):
        self.share(self.top, self.other)
        for folder, expected in ((self.top, "r"), (self.sub, "r"), (self.secret, "")):
            self.assertEqual(self.may(folder, self.other), expected)
            self.assertEqual(self.may(self.files[folder], self.other), expected)

    def test_a_folder_for_an_editor(self):
        self.share(self.top, self.other, "edit")
        self.assertEqual(self.may(self.sub, self.other), "rw")
        self.assertEqual(self.may(self.files[self.sub], self.other), "rwc")
        mine = self.File.with_user(self.other).create(
            {"name": "new.txt", "directory_id": self.sub.id, "content": CONTENT}
        )
        self.Directory.with_user(self.other).create(
            {"name": "Deeper", "parent_id": self.sub.id}
        )
        with self.assertRaises(AccessError):
            mine.unlink()
        with self.assertRaises(AccessError):
            self.File.with_user(self.other).create(
                {"name": "no.txt", "directory_id": self.secret.id, "content": CONTENT}
            )

    def test_it_ends_by_itself(self):
        now = fields.Datetime.now()
        for target in (self.file, self.top):
            self.share(target, self.other, "edit", now + timedelta(hours=1))
            self.assertIn("r", self.may(self.file, self.other))
            with freeze_time(now + timedelta(hours=2)):
                self.assertEqual(self.may(self.file, self.other), "")
                self.assertEqual(self.may(target, self.other), "")
                self.assertFalse(
                    self.File.with_user(self.other).search(
                        [("pan_shared_with_me", "=", True)]
                    )
                )
            target.pan_access_ids.unlink()

    def test_removed_is_closed_at_once(self):
        row = self.share(self.file, self.other)
        self.assertEqual(self.may(self.file, self.other), "r")
        row.with_user(self.editor).unlink()
        self.assertEqual(self.may(self.file, self.other), "")

    def test_only_for(self):
        """Of the folder only for some: not for who it was shared with. The file
        itself shared: they are named."""
        self.file.pan_access_group_ids = self.few
        self.share(self.top, self.other)
        self.assertEqual(self.may(self.file, self.other), "")
        self.assertEqual(self.may(self.top, self.other), "r")
        self.share(self.file, self.other)
        self.assertEqual(self.may(self.file, self.other), "r")

    def test_an_archived_file_is_closed(self):
        self.share(self.file, self.other)
        self.share(self.top, self.viewer)
        self.file.active = False
        one = self.File.with_user(self.other).with_context(active_test=False)
        self.assertFalse(one.search([("id", "=", self.file.id)]))
        self.assertFalse(self.file.with_user(self.other).has_access("read"))

    def test_the_visitor_is_nobody(self):
        with self.assertRaises(UserError):
            self.share(self.file, self.public)
        # Not even with a row somebody made past the check.
        self.env["pan.documents.access"].create(
            {"file_id": self.file.id, "partner_id": self.public.partner_id.id}
        )
        self.assertEqual(self.may(self.file, self.public), "")

    def test_the_folder_of_a_record_follows_the_record(self):
        partner = self.company()
        partner.message_post(body="x", attachments=[("m.txt", b"margin")])
        folder = self.folder_of(partner)
        for target in (folder, folder.file_ids, folder.parent_id):
            for user in (self.manager, self.editor):
                with self.assertRaises(AccessError):
                    self.share(target, self.portal, by=user)
            # Nor with a row that is there anyway.
            self.env["pan.documents.access"].create(
                {
                    target._pan_share_field: target.id,
                    "partner_id": self.portal.partner_id.id,
                    "role": "edit",
                }
            )
        self.assertEqual(self.may(folder, self.portal), "")
        self.assertEqual(self.may(folder.file_ids, self.portal), "")


class TestWhoShares(ShareCase):
    def test_never_more_than_one_has(self):
        with self.assertRaises(AccessError):  # reads only
            self.share(self.file, self.other, by=self.viewer)
        self.file.pan_owner_id = self.viewer
        self.share(self.file, self.other, by=self.viewer)
        with self.assertRaises(AccessError):
            self.share(self.file, self.other, "edit", by=self.viewer)
        for user in (self.other, self.plain, self.portal, self.public):
            with self.assertRaises(AccessError):
                self.share(self.file, self.plain, by=user)

    def test_a_manager_who_cannot_open_it_does_not_share_it(self):
        with self.assertRaises(AccessError):
            self.share(self.file, self.other, by=self.manager)
        self.views.explicit_user_ids += self.manager
        self.share(self.file, self.other, by=self.manager)
        with self.assertRaises(AccessError):
            self.share(self.file, self.other, "edit", by=self.manager)

    def test_who_has_it_by_a_share_does_not_pass_it_on(self):
        self.share(self.top, self.other, "edit")
        self.share(self.file, self.other, "edit")
        file, folder = (one.with_user(self.other) for one in (self.file, self.top))
        for target in (self.file, self.top):
            with self.assertRaises(AccessError):
                self.share(target, self.plain, by=self.other)
            with self.assertRaises(AccessError):
                target.with_user(self.other).get_portal_url()
            with self.assertRaises(AccessError):
                target.with_user(self.other)._pan_set_general(link=True)
            with self.assertRaises(AccessError):
                target.with_user(self.other).action_pan_share()
        own = self.Directory.with_user(self.manager).create(
            {"name": "Of other", "parent_id": self.folder("company").id}
        )
        for one, values in (
            (file, {"directory_id": own.id}),
            (file, {"directory_id": self.sub.id}),
            (file, {"pan_owner_id": self.other.id}),
            (
                file,
                {"pan_access_group_ids": [Command.clear(), Command.link(self.few.id)]},
            ),
            (file, {"pan_link_until": "2030-01-01"}),
            (folder, {"parent_id": own.id}),
            (folder, {"pan_owner_id": self.other.id}),
        ):
            with self.assertRaises(AccessError), self.env.cr.savepoint():
                one.write(values)
                self.env.flush_all()
        self.assertFalse(
            self.file.with_user(self.other)._get_share_url().count("token=")
        )

    def test_the_token_is_not_for_a_reader(self):
        self.file.get_portal_url()
        self.share(self.file, self.other)
        self.assertTrue(self.file.access_token)
        for user in (self.other, self.viewer, self.portal):
            with self.assertRaises(AccessError):
                self.file.with_user(user).read(["access_token"])
            with self.assertRaises(AccessError):
                self.File.with_user(user).search(
                    [("access_token", "=", self.file.access_token)]
                )

    def test_rows_by_rpc(self):
        """Every way to make or change a row oneself."""
        Access = self.env["pan.documents.access"]
        for user in (self.viewer, self.other, self.plain, self.portal):
            for target in ({"file_id": self.file.id}, {"directory_id": self.top.id}):
                with self.assertRaises(AccessError):
                    Access.with_user(user).create(
                        dict(target, partner_id=user.partner_id.id, role="view")
                    )
                with self.assertRaises(UserError):
                    Access.with_user(user).with_context(
                        **{f"default_{name}": value for name, value in target.items()}
                    ).create({"partner_id": user.partner_id.id})
        row = self.share(self.file, self.other)
        for user in (self.viewer, self.other):
            with self.assertRaises(AccessError):
                row.with_user(user).write({"role": "edit"})
            with self.assertRaises(AccessError):
                row.with_user(user).unlink()
        mine = row.with_user(self.editor)
        for values in (
            {"file_id": self.files[self.secret].id},
            {"partner_id": self.portal.partner_id.id},
            {"access_token": "x"},
            {"last_access_date": "2020-01-01"},
        ):
            with self.assertRaises(AccessError):
                mine.write(values)
        with self.assertRaises(AccessError):
            mine.read(["access_token"])
        for one in (self.file, self.top):
            with self.assertRaises(AccessError):
                one.with_user(self.manager).sudo(False).write(
                    {"pan_access_ids": [Command.create({"partner_id": 1})]}
                )
            for values in (
                {"pan_internal_access": "edit"},
                {"pan_link_password": "x"},
            ):
                with self.assertRaises(AccessError):
                    one.with_user(self.editor).write(values)

    def test_who_sees_who_has_access(self):
        row = self.share(self.file, self.other)
        Access = self.env["pan.documents.access"]
        self.assertTrue(Access.with_user(self.viewer).search([("id", "=", row.id)]))
        self.assertFalse(Access.with_user(self.manager).search([("id", "=", row.id)]))
        with self.assertRaises(AccessError):
            Access.with_user(self.portal).search([])

    def test_a_customer_makes_no_file_past_the_portal(self):
        """dms makes a record as superuser and asks for the folder only."""
        self.share(self.top, self.portal, "edit")
        with self.assertRaises(AccessError):
            self.File.with_user(self.portal).create(
                {"name": "x.txt", "directory_id": self.top.id, "content": CONTENT}
            )
        with self.assertRaises(AccessError):
            self.Directory.with_user(self.portal).create(
                {"name": "X", "parent_id": self.top.id}
            )

    def test_without_the_app_a_file_is_only_viewed(self):
        for who in (self.portal, self.plain, self.guest):
            with self.assertRaises(UserError):
                self.share(self.file, who, "edit")

    def test_twice_the_same_person(self):
        row = self.share(self.file, self.other)
        again = self.share(self.file, self.other, "edit")
        self.assertEqual(row, again)
        self.assertEqual(row.role, "edit")


class TestShareFollows(ShareCase):
    """Moves, copies, 'Only for', companies and merged contacts."""

    def test_a_move_to_a_closed_place_ends_it(self):
        self.share(self.file, self.other)
        self.file.pan_internal_access = "view"
        self.file.with_user(self.editor).directory_id = self.sub
        self.assertTrue(self.file.pan_access_ids)
        self.file.with_user(self.editor).directory_id = self.secret
        self.assertFalse(self.file.pan_access_ids)
        self.assertFalse(self.file.pan_internal_access)
        self.assertIn("Sharing ended", self.file.message_ids[:1].body)
        self.assertEqual(self.may(self.file, self.other), "")

    def test_what_is_in_a_folder_that_moves(self):
        self.share(self.files[self.sub], self.other)
        self.share(self.sub, self.other)
        place = self.closed("Place", self.folder("company"), self.edits)
        self.sub.parent_id = place
        self.assertFalse(self.sub.pan_access_ids)
        self.assertFalse(self.files[self.sub].pan_access_ids)

    def test_other_groups_and_only_for(self):
        self.share(self.file, self.other)
        self.share(self.top, self.other)
        self.file.pan_access_group_ids = self.few
        self.assertFalse(self.file.pan_access_ids)
        self.assertTrue(self.top.pan_access_ids)
        self.top.group_ids = [Command.unlink(self.views.id)]
        self.assertFalse(self.top.pan_access_ids)

    def test_out_of_a_folder_every_colleague_opens(self):
        self.sub.pan_internal_access = "view"
        file = self.files[self.sub]
        self.share(file, self.portal)
        file.directory_id = self.top
        self.assertFalse(file.pan_access_ids)

    def test_a_copy_is_not_shared(self):
        self.share(self.file, self.other)
        self.share(self.top, self.other)
        self.file.pan_internal_access = "view"
        deeper = self.Directory.create({"name": "Deeper", "parent_id": self.sub.id})
        self.share(deeper, self.other)
        for one in (self.file, deeper):
            twin = one.with_user(self.editor).copy()
            self.assertFalse(twin.sudo().pan_access_ids)
            self.assertFalse(twin.sudo().pan_internal_access)

    def test_moving_a_folder_gives_nobody_more(self):
        """Into a folder that is shared, by who is no manager."""
        place = self.Directory.with_user(self.editor).create(
            {"name": "Open", "parent_id": self.top.id}
        )
        moved = self.Directory.with_user(self.editor).create(
            {"name": "Moved", "parent_id": self.sub.id}
        )
        self.share(place, self.other)
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            moved.parent_id = place

    def test_companies(self):
        ours = self.env.company
        theirs = self.env["res.company"].create({"name": "Second Company"})
        far = new_test_user(
            self.env,
            login="sh_far",
            groups=USER,
            company_id=theirs.id,
            company_ids=[Command.set(theirs.ids)],
        )
        self.top.pan_company_id = ours
        self.assertEqual(self.file.pan_company_id, ours)
        for target in (self.file, self.top):
            with self.assertRaises(UserError):
                self.share(target, far)
            self.env["pan.documents.access"].create(
                {target._pan_share_field: target.id, "partner_id": far.partner_id.id}
            )
            self.assertEqual(self.may(self.file, far), "")
        self.file.pan_internal_access = "view"
        self.assertEqual(self.may(self.file, far), "")
        self.assertEqual(self.may(self.file, self.other), "r")

    def test_another_company_ends_it(self):
        theirs = self.env["res.company"].create({"name": "Second Company"})
        self.top.pan_company_id = False
        self.share(self.file, self.other)
        self.file.pan_company_id = theirs
        self.assertFalse(self.file.pan_access_ids)

    def test_two_contacts_become_one(self):
        """Core deletes one of the two rows at random."""
        soon = fields.Datetime.now() + timedelta(days=1)
        self.share(self.top, self.portal, "edit", soon)
        self.share(self.top, self.guest)
        self.share(self.file, self.guest)
        wizard = self.env["base.partner.merge.automatic.wizard"].create({})
        wizard._merge((self.guest | self.portal.partner_id).ids, self.portal.partner_id)
        row = self.top.pan_access_ids
        self.assertEqual(row.partner_id, self.portal.partner_id)
        self.assertEqual((row.role, row.expiration_date), ("view", False))
        self.assertEqual(self.file.pan_access_ids.partner_id, self.portal.partner_id)
        self.assertEqual(self.may(self.file, self.portal), "r")

    def test_a_deleted_person_or_file_takes_it_along(self):
        self.share(self.file, self.guest)
        self.guest.unlink()
        self.assertFalse(self.file.pan_access_ids)


class TestEveryColleague(ShareCase):
    def general(self, target, by=None, **values):
        self.env.flush_all()
        target.with_user(by or self.editor)._pan_set_general(**values)
        self.env.invalidate_all()

    def test_a_file(self):
        self.general(self.file, internal="view")
        for user, expected in (
            (self.other, "r"),
            (self.plain, "r"),
            (self.portal, ""),
            (self.public, ""),
            (self.editor, "rwcu"),
        ):
            self.assertEqual(self.may(self.file, user), expected)
        self.assertEqual(self.may(self.top, self.other), "")
        self.general(self.file, internal="edit")
        self.assertEqual(self.may(self.file, self.other), "rw")
        self.general(self.file, internal=False)
        self.assertEqual(self.may(self.file, self.other), "")

    def test_a_folder_is_up_to_a_manager(self):
        with self.assertRaises(AccessError):
            self.general(self.top, internal="view")
        self.edits.explicit_user_ids += self.manager
        self.general(self.top, by=self.manager, internal="edit")
        self.assertEqual(self.may(self.sub, self.other), "rw")
        self.assertEqual(self.may(self.secret, self.other), "")
        self.assertEqual(self.may(self.top, self.portal), "")

    def test_only_for_stays_closed(self):
        self.edits.explicit_user_ids += self.manager
        self.general(self.top, by=self.manager, internal="view")
        self.file.pan_access_group_ids = self.few
        self.file.pan_internal_access = "view"
        self.assertEqual(self.may(self.file, self.other), "")

    def test_no_more_than_one_has(self):
        self.file.pan_owner_id = self.viewer
        self.general(self.file, by=self.viewer, internal="view")
        with self.assertRaises(AccessError):
            self.general(self.file, by=self.viewer, internal="edit")


class TestShareDialog(ShareCase):
    def wizard(self, target, user=None, **values):
        Wizard = self.env["pan.documents.share"].with_user(user or self.editor)
        return Wizard.with_context(
            active_model=target._name, active_id=target.id
        ).create(values)

    def mails(self):
        return self.env["mail.mail"].sudo().search([], order="id")

    def test_as_it_is_on_the_screen(self):
        for target in (self.file, self.sub):
            self.share(target, self.other, by=self.editor)
            Wizard = self.env["pan.documents.share"].with_user(self.editor)
            Wizard = Wizard.with_context(active_model=target._name, active_id=target.id)
            with Form(Wizard) as dialog:
                self.assertEqual(len(dialog.access_ids), 1)
                dialog.partner_ids.add(self.portal.partner_id)
            row = Command.update(target.pan_access_ids.id, {"role": "edit"})
            dialog.record.access_ids = [row]
            dialog.record.action_share()
            rows = target.pan_access_ids
            self.assertEqual(
                {row.partner_id: row.role for row in rows},
                {self.other.partner_id: "edit", self.portal.partner_id: "view"},
            )

    def test_share_with_a_mail(self):
        before = self.mails()
        until = fields.Datetime.now() + timedelta(days=5)
        self.wizard(
            self.file,
            partner_ids=[Command.set((self.guest | self.portal.partner_id).ids)],
            expiration_date=until,
            message="Have a look <b>",
        ).action_share()
        rows = self.file.pan_access_ids
        self.assertEqual(rows.partner_id, self.guest | self.portal.partner_id)
        self.assertEqual(rows.mapped("expiration_date"), [until, until])
        self.assertEqual(rows.shared_by_id, self.editor)
        mails = self.mails() - before
        self.assertEqual(len(mails), 2)
        for mail in mails:
            self.assertFalse(mail.model or mail.res_id)
            self.assertIn("Have a look &lt;b&gt;", mail.body_html)
        guest = rows.filtered(lambda r: r.partner_id == self.guest)
        portal = rows - guest
        bodies = {mail.recipient_ids: mail.body_html for mail in mails}
        self.assertIn(guest.access_token, bodies[self.guest])
        self.assertNotIn(portal.access_token, bodies[self.portal.partner_id])
        self.assertNotIn("access_token", bodies[self.portal.partner_id])
        self.assertNotIn(
            guest.access_token, "".join(self.file.message_ids.mapped("body"))
        )

    def test_no_mail_when_not_asked_except_without_a_login(self):
        before = self.mails()
        self.wizard(
            self.file,
            partner_ids=[Command.set((self.guest | self.portal.partner_id).ids)],
            notify=False,
        ).action_share()
        self.assertEqual((self.mails() - before).recipient_ids, self.guest)
        self.guest.email = False
        with self.assertRaises(UserError):
            self.wizard(
                self.top, partner_ids=[Command.set(self.guest.ids)], notify=False
            ).action_share()

    def test_the_mail_is_in_the_language_of_its_reader(self):
        self.env["res.lang"]._activate_lang("nl_NL")
        self.env["ir.module.module"].search(
            [("name", "=", "pan_documents")]
        )._update_translations(["nl_NL"])
        self.guest.lang = "nl_NL"
        before = self.mails()
        self.wizard(self.file, partner_ids=[Command.set(self.guest.ids)]).action_share()
        self.assertIn("heeft", (self.mails() - before).body_html)

    def test_rows_are_changed_in_the_dialog(self):
        row = self.share(self.file, self.other)
        wizard = self.wizard(self.file)
        self.assertEqual(wizard.access_ids, row)
        wizard.write({"access_ids": [Command.update(row.id, {"role": "edit"})]})
        self.assertEqual(row.role, "edit")
        row.with_user(self.editor).action_pan_remove()
        self.assertFalse(row.exists())

    def test_who_cannot_share_gets_no_dialog(self):
        for user in (self.viewer, self.other):
            with self.assertRaises(AccessError):
                self.wizard(self.file, user)
        wizard = self.wizard(self.file, partner_ids=[Command.set(self.guest.ids)])
        wizard.with_user(self.editor).sudo().file_id = self.files[self.secret]
        self.edits.explicit_user_ids -= self.editor
        with self.assertRaises(AccessError):
            wizard.action_share()

    def test_one_share_in_the_action_menu(self):
        for model in ("dms.file", "dms.directory"):
            actions = self.env["ir.actions.actions"].with_user(self.manager)
            names = [a["name"] for a in actions.get_bindings(model)["action"]]
            self.assertEqual(names.count("Share"), 1)


@tagged("post_install", "-at_install")
class TestSharePortal(ShareCase, HttpCase):
    def page(self, path, **kw):
        self.env.flush_all()
        return self.url_open(path, **kw)

    def test_a_portal_user(self):
        file = self.files[self.secret]
        row = self.share(file, self.portal)
        self.share(self.sub, self.portal)
        self.authenticate("sh_portal", "sh_portal")
        page = self.page("/my/dms").text
        self.assertIn("Secret.txt", page)
        self.assertIn(f"/my/dms/directory/{self.sub.id}", page)
        self.assertNotIn("Team", page)
        folder = self.page(f"/my/dms/directory/{self.sub.id}")
        self.assertIn("Sub.txt", folder.text)
        self.assertNotIn("Secret.txt", folder.text)
        self.assertNotIn("Team", folder.text)
        self.assertNotIn("o_pan_upload", folder.text)
        got = self.page(f"/my/dms/file/{file.id}/download")
        self.assertEqual(got.content, b"plan")
        self.assertEqual(
            self.page(f"/web/content/dms.file/{file.id}/content").content, b"plan"
        )
        row.invalidate_recordset()
        self.assertTrue(row.last_access_date)
        row.expiration_date = fields.Datetime.now() - timedelta(seconds=1)
        got = self.page(f"/my/dms/file/{file.id}/download", allow_redirects=False)
        self.assertEqual(got.status_code, 303)
        got = self.page(f"/web/content/dms.file/{file.id}/content")
        self.assertEqual(got.status_code, 404)
        self.assertNotIn("Secret.txt", self.page("/my/dms").text)

    def test_the_home_page_counts_it(self):
        def count():
            self.env.flush_all()
            return self.make_jsonrpc_request(
                "/my/counters", {"counters": ["dms_directory_count"]}
            )["dms_directory_count"]

        self.authenticate("sh_portal", "sh_portal")
        before = count()  # OCA's demo data has folders for everybody
        self.share(self.file, self.portal)
        self.assertEqual(count(), before + 1)

    def test_a_customer_does_not_read_what_colleagues_say(self):
        self.share(self.file, self.portal)
        message = self.file.message_post(
            body="too expensive", subtype_xmlid="mail.mt_comment"
        )
        self.env.flush_all()
        self.assertFalse(
            self.env["mail.message"]
            .with_user(self.portal)
            .search([("model", "=", "dms.file"), ("res_id", "=", self.file.id)])
        )
        with self.assertRaises(AccessError):
            message.with_user(self.portal).read(["body"])
        self.authenticate("sh_portal", "sh_portal")
        answer = self.url_open(
            "/mail/thread/messages",
            json={
                "params": {
                    "thread_model": "dms.file",
                    "thread_id": self.file.id,
                    "fetch_params": {},
                }
            },
        )
        self.assertNotIn("too expensive", answer.text)

    def test_a_contact_without_a_login(self):
        row = self.share(self.sub, self.guest)
        key = row.access_token
        path = f"/my/dms/directory/{self.sub.id}"
        page = self.page(f"{path}?access_token={key}").text
        self.assertIn("Sub.txt", page)
        self.assertNotIn("Secret", page)
        self.assertNotIn("Team", page)
        file = self.files[self.sub]
        download = f"/my/dms/file/{file.id}/download?access_token={key}"
        self.assertEqual(self.page(download).content, b"plan")
        up = self.page(f"/my/dms/directory/{self.top.id}?access_token={key}")
        self.assertNotIn("Team.txt", up.text)
        row.expiration_date = fields.Datetime.now() - timedelta(seconds=1)
        self.assertNotEqual(self.page(download).content, b"plan")
        row.expiration_date = False
        row.unlink()
        self.assertNotEqual(self.page(download).content, b"plan")

    def test_the_personal_link_of_a_file(self):
        row = self.share(self.file, self.guest)
        for file, opens in ((self.file, True), (self.files[self.sub], False)):
            got = self.page(
                f"/my/dms/file/{file.id}/download?access_token={row.access_token}"
            )
            self.assertEqual(got.content == b"plan", opens)
        self.file.active = False
        got = self.page(
            f"/my/dms/file/{self.file.id}/download?access_token={row.access_token}"
        )
        self.assertNotEqual(got.content, b"plan")
