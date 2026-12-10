# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64

from odoo.exceptions import AccessError
from odoo.tests import HttpCase, new_test_user, tagged

from .common import DocumentsCase


class TestAccess(DocumentsCase):
    """A file in a record's folder is readable by whoever reads the record."""

    def file_on(self, record, name="contract.txt"):
        record.message_post(body="File", attachments=[(name, b"secret terms")])
        return self.File.search(
            [("directory_id", "=", self.folder_of(record).id), ("name", "=", name)]
        )

    def assertReads(self, user, dms_file):
        self.assertEqual(
            self.File.with_user(user).search([("id", "=", dms_file.id)]), dms_file
        )
        dms_file.with_user(user).check_access("read")
        self.assertEqual(
            base64.b64decode(dms_file.with_user(user).content), b"secret terms"
        )

    def assertBlind(self, user, dms_file):
        self.assertFalse(self.File.with_user(user).search([("id", "=", dms_file.id)]))
        with self.assertRaises(AccessError):
            dms_file.with_user(user).check_access("read")

    def test_sale_order_follows_the_order(self):
        self.require("sale.order", "Sales")
        own = self.user("own_seller", "base.group_user,sales_team.group_sale_salesman")
        every = self.user(
            "all_seller", "base.group_user,sales_team.group_sale_salesman_all_leads"
        )
        order = self.order(user_id=self.env.user.id)
        dms_file = self.file_on(order)
        with self.assertRaises(AccessError):
            order.with_user(own).check_access("read")
        self.assertBlind(own, dms_file)
        self.assertReads(every, dms_file)
        mine = self.order(user_id=own.id)
        self.assertReads(own, self.file_on(mine))

    def test_project_follows_the_project(self):
        self.require("project.project", "Project")
        member = self.user("pm_member", "base.group_user,project.group_project_user")
        outsider = self.user(
            "pm_outsider", "base.group_user,project.group_project_user"
        )
        project = self.project(privacy_visibility="followers")
        project.message_subscribe(partner_ids=member.partner_id.ids)
        dms_file = self.file_on(project)
        self.assertReads(member, dms_file)
        self.assertBlind(outsider, dms_file)

    def test_customer_file_is_readable_by_employees(self):
        employee = self.user("employee", "base.group_user")
        self.assertReads(employee, self.file_on(self.company()))

    def test_company_folder_follows_the_documents_groups(self):
        inbox = self.folder("inbox")
        dms_file = self.File.create(
            {
                "name": "board-minutes.txt",
                "directory_id": inbox.id,
                "content": base64.b64encode(b"secret terms"),
            }
        )
        employee = self.user("plain", "base.group_user")
        doc_user = self.user("doc_user", "base.group_user,dms.group_dms_user")
        doc_manager = self.user("doc_manager", "base.group_user,dms.group_dms_manager")
        self.assertBlind(employee, dms_file)
        self.assertReads(doc_user, dms_file)
        dms_file.with_user(doc_user).write({"name": "minutes.txt"})
        with self.assertRaises(AccessError):
            dms_file.with_user(doc_user).unlink()
        dms_file.with_user(doc_manager).unlink()
        self.assertFalse(dms_file.exists())


class TestPortal(DocumentsCase):
    """A customer on the portal sees none of the record folders."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer = cls.env["res.partner"].create(
            {"name": "Portal Customer", "is_company": True}
        )
        cls.portal = new_test_user(
            cls.env, login="portal_buyer", groups="base.group_portal"
        )
        cls.portal.partner_id.parent_id = cls.customer

    def note_on(self, record, name):
        record.message_post(
            body="Our margin",
            attachments=[(name, b"internal margin")],
            subtype_xmlid="mail.mt_note",
        )
        return self.File.search(
            [("directory_id", "=", self.folder_of(record).id), ("name", "=", name)]
        )

    def assertHidden(self, record, dms_file):
        # The portal user can read the record itself: that is what dms's
        # inheritance would have turned into the files.
        record.with_user(self.portal).check_access("read")
        self.assertTrue(dms_file)
        Files = self.File.with_user(self.portal)
        self.assertFalse(Files.search([("id", "=", dms_file.id)]))
        with self.assertRaises(AccessError):
            dms_file.with_user(self.portal).check_access("read")
        folder = dms_file.directory_id
        self.assertFalse(
            self.Directory.with_user(self.portal).search([("id", "=", folder.id)])
        )
        roots = self.Directory.with_user(self.portal)._get_own_root_directories()
        self.assertNotIn(folder.id, roots)
        self.assertNotIn(folder.parent_id.id, roots)

    def test_internal_note_on_the_customer(self):
        self.assertHidden(self.customer, self.note_on(self.customer, "quote.pdf"))

    def test_internal_note_on_their_order(self):
        order = self.order(partner=self.customer)
        order.message_subscribe(partner_ids=self.customer.ids)
        self.assertHidden(order, self.note_on(order, "margin.xlsx"))

    def test_employees_keep_the_inherited_access(self):
        dms_file = self.note_on(self.customer, "kept.pdf")
        employee = self.user("still_reads", "base.group_user")
        dms_file.with_user(employee).check_access("read")


@tagged("post_install", "-at_install")
class TestPortalPage(HttpCase):
    def test_my_documents_page_lists_no_record_folder(self):
        customer = self.env["res.partner"].create(
            {"name": "Zebra Portal Corp", "is_company": True}
        )
        customer.message_post(
            body="x", attachments=[("z.txt", b"z")], subtype_xmlid="mail.mt_note"
        )
        portal = new_test_user(
            self.env, login="portal_page", groups="base.group_portal"
        )
        portal.partner_id.parent_id = customer
        self.authenticate("portal_page", "portal_page")
        response = self.url_open("/my/dms")
        self.assertEqual(response.status_code, 200)
        setup = self.env["pan.documents.setup"]
        for folder in setup._pan_folder_of(customer) | setup._pan_root("res.partner"):
            self.assertTrue(folder)
            self.assertNotIn(f"/my/dms/directory/{folder.id}", response.text)
