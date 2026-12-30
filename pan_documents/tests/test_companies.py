# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64

from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import Form, new_test_user

from .common import DocumentsCase

CONTENT = base64.b64encode(b"x")


class TestCompanies(DocumentsCase):
    """In the shared folders everyone sees what is of their own company."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.first = cls.env.company
        cls.second = cls.env["res.company"].create({"name": "Second Company"})

        def person(login, companies, groups="dms.group_dms_user"):
            return new_test_user(
                cls.env,
                login=login,
                groups=f"base.group_user,{groups}",
                company_id=companies[0].id,
                company_ids=[Command.set(companies.ids)],
            )

        cls.ann = person("co_ann", cls.first)
        cls.bea = person("co_bea", cls.second)
        cls.both = person("co_both", cls.first | cls.second)
        cls.manager = person("co_man", cls.second | cls.first, "dms.group_dms_manager")
        cls.inbox = cls.folder(cls, "inbox")

    def add(self, user, name, folder=None):
        return self.File.with_user(user).create(
            {
                "name": name,
                "directory_id": (folder or self.inbox).id,
                "content": CONTENT,
            }
        )

    def sees(self, user, record, companies=None):
        self.env.flush_all()
        self.env.invalidate_all()
        env = self.env(user=user, su=False)
        if companies:
            env = env(context={"allowed_company_ids": companies.ids})
        found = env[record._name].search([("id", "=", record.id)])
        self.assertEqual(bool(found), found.has_access("read") and bool(found))
        self.assertEqual(bool(found), record.with_env(env).has_access("read"))
        return bool(found)

    def test_a_file_in_the_inbox(self):
        dms_file = self.add(self.bea, "b.txt")
        self.assertEqual(dms_file.pan_company_id, self.second)
        self.assertTrue(self.sees(self.bea, dms_file))
        self.assertFalse(self.sees(self.ann, dms_file))
        self.assertTrue(self.sees(self.both, dms_file, self.first | self.second))
        self.assertFalse(self.sees(self.both, dms_file, self.first))
        self.assertTrue(self.sees(self.ann, self.inbox))
        self.assertTrue(self.sees(self.bea, self.inbox))

    def test_a_folder_and_what_is_in_it(self):
        folder = self.Directory.with_user(self.bea).create(
            {"name": "Ours", "parent_id": self.inbox.id}
        )
        dms_file = self.add(self.bea, "b.txt", folder)
        for one in (folder, dms_file):
            self.assertFalse(self.sees(self.ann, one))
            self.assertTrue(self.sees(self.bea, one))
        # A move takes on the company of the folder.
        mine = self.add(self.both, "both.txt")
        self.assertEqual(mine.pan_company_id, self.first)
        both = self.first | self.second
        mine.with_context(allowed_company_ids=both.ids).directory_id = folder
        self.assertEqual(mine.pan_company_id, self.second)

    def test_a_manager_opens_it_to_every_company(self):
        folder = self.Directory.with_user(self.bea).create(
            {"name": "Ours", "parent_id": self.inbox.id}
        )
        dms_file = self.add(self.bea, "b.txt")
        for one in (folder, dms_file):
            with self.assertRaises(AccessError):
                one.with_user(self.bea).pan_company_id = False
            one.with_user(self.manager).pan_company_id = False
            self.assertTrue(self.sees(self.ann, one))
        inside = self.add(self.ann, "a.txt", folder)
        folder.sudo().pan_company_id = self.second
        self.assertEqual(inside.pan_company_id, self.second)

    def test_records_follow_the_record(self):
        partner = self.company()
        partner.message_post(body="x", attachments=[("c.txt", b"c")])
        dms_file = self.folder_of(partner).file_ids
        self.assertFalse(dms_file.pan_company_id)
        self.assertTrue(self.sees(self.bea, dms_file))

    def test_a_form_is_for_the_company_one_works_in(self):
        """The form sends the company field of who has more than one."""
        for user, company in ((self.both, self.first), (self.manager, self.second)):
            for model, folder in (
                ("dms.file", "directory_id"),
                ("dms.directory", "parent_id"),
            ):
                with Form(self.env[model].with_user(user)) as form:
                    form.name = "form.txt"
                    form[folder] = self.inbox
                    if model == "dms.file":
                        form.content = CONTENT
                    self.assertEqual(form.pan_company_id, company)
                self.assertEqual(form.record.pan_company_id, company)
                form.record.sudo().unlink()

    def test_only_a_manager_makes_it_for_every_company(self):
        def add(user):
            return self.File.with_user(user).create(
                {
                    "name": "shared.txt",
                    "directory_id": self.inbox.id,
                    "content": CONTENT,
                    "pan_company_id": False,
                }
            )

        mine = add(self.both)
        self.assertEqual(mine.pan_company_id, self.first)
        mine.sudo().unlink()
        self.assertFalse(add(self.manager).pan_company_id)

    def test_out_of_a_records_folder(self):
        """It follows the record no more, so it is for one company then."""
        for owner, user, company in (
            (self.second, self.bea, self.second),
            (self.second, self.manager, self.second),
            (self.env["res.company"], self.both, self.first),
        ):
            with self.subTest(owner=owner.name, user=user.login):
                user.group_ids |= self.env.ref("base.group_partner_manager")
                partner = self.company()
                partner.company_id = owner
                partner.message_post(body="x", attachments=[("price.txt", b"p")])
                dms_file = self.folder_of(partner).file_ids.with_user(user)
                other = self.ann if company == self.second else self.bea
                copy = dms_file.copy({"directory_id": self.inbox.id})
                self.assertEqual(copy.sudo().pan_company_id, company)
                self.assertFalse(self.sees(other, copy))
                copy.sudo().unlink()
                dms_file.directory_id = self.inbox
                self.assertEqual(dms_file.sudo().pan_company_id, company)
                self.assertFalse(self.sees(other, dms_file))
                dms_file.sudo().unlink()

    def test_the_setup_is_shared(self):
        for role in ("company", "inbox", "purchases"):
            self.assertFalse(self.folder(role).pan_company_id)
