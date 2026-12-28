# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError, UserError, ValidationError

from ..hooks import _open_again
from ..models.pan_documents_app import DEFAULTS
from .common import DocumentsCase

INTERNAL = "base.group_user,dms.group_dms_user"


class AppsCase(DocumentsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.App = cls.env["pan.documents.app"]

    def app(self, model, enabled=True):
        app = self.App.search([("model", "=", model)])
        self.assertTrue(app, model)
        app.enabled = enabled
        return app

    def attach(self, record, name="scan.pdf", **values):
        values = {"raw": b"content", **values}
        return self.env["ir.attachment"].create(
            dict(values, name=name, res_model=record._name, res_id=record.id)
        )

    def file_of(self, attachment):
        return self.File.search([("attachment_id", "=", attachment.id)])


class TestApps(AppsCase):
    def setUp(self):
        super().setUp()
        self.require("purchase.order", "Purchase")
        self.vendor = self.company("Vendor")
        self.app("purchase.order")

    def purchase(self, **values):
        return self.env["purchase.order"].create(
            dict(values, partner_id=self.vendor.id)
        )

    def test_folder_comes_with_the_first_file(self):
        order = self.purchase()
        self.assertFalse(self.folder_of(order))
        attachment = self.attach(order)
        folder = self.folder_of(order)
        self.assertEqual(folder.name, order.name)
        self.assertEqual(folder.parent_id, self.app("purchase.order").directory_id)
        self.assertEqual(self.file_of(attachment).directory_id, folder)
        self.attach(order)
        self.assertEqual(len(folder.file_ids), 2)
        self.assertEqual(len(set(folder.file_ids.mapped("name"))), 2)

    def test_off_files_nothing(self):
        order = self.purchase()
        self.app("purchase.order", enabled=False)
        self.assertFalse(self.file_of(self.attach(order)))

    def test_attachment_made_first_and_linked_later(self):
        """As the chatter does."""
        order = self.purchase()
        attachment = self.env["ir.attachment"].create(
            {"name": "late.pdf", "raw": b"x", "res_model": "mail.compose.message"}
        )
        self.assertFalse(self.file_of(attachment))
        order.message_post(body="Here", attachment_ids=attachment.ids)
        self.assertEqual(self.file_of(attachment).directory_id, self.folder_of(order))

    def test_attachment_that_goes_away(self):
        order, other = self.purchase(), self.purchase()
        attachment = self.attach(order)
        dms_file = self.file_of(attachment)
        attachment.res_id = other.id
        self.assertEqual(dms_file.directory_id, self.folder_of(other))
        attachment.write({"res_model": "res.users", "res_id": self.env.uid})
        self.assertFalse(dms_file.exists())
        self.assertTrue(attachment.exists())
        self.assertEqual(attachment.raw, b"content")

    def test_rename(self):
        order = self.purchase()
        self.attach(order)
        order.name = "PO/9 new"
        self.assertEqual(self.folder_of(order).name, "PO/9 new")

    def test_logo_is_no_document(self):
        self.require("product.template", "Products")
        self.app("product.template")
        product = self.env["product.template"].create({"name": "Pump"})
        attachment = self.attach(product, res_field="image_1920")
        self.assertFalse(self.file_of(attachment))

    def test_variant_goes_to_its_product(self):
        self.app("product.template")
        product = self.env["product.template"].create({"name": "Pump"})
        attachment = self.attach(product.product_variant_id)
        dms_file = self.file_of(attachment)
        self.assertEqual(dms_file.directory_id, self.folder_of(product))
        self.assertEqual(dms_file.pan_of_model, "product.product")
        self.assertEqual(dms_file.pan_of_id, product.product_variant_id.id)
        dms_file.content = "bmV3"
        self.assertEqual(attachment.raw, b"new")

    def test_read_follows_the_record(self):
        order = self.purchase()
        dms_file = self.file_of(self.attach(order, "secret offer.pdf"))
        buyer = self.user("buyer", f"{INTERNAL},purchase.group_purchase_user")
        other = self.user("warehouse", INTERNAL)
        self.assertEqual(
            self.File.with_user(buyer).browse(dms_file.id).name, "secret offer.pdf"
        )
        found = self.File.with_user(other).search([("name", "=", "secret offer.pdf")])
        self.assertFalse(found)
        with self.assertRaises(AccessError):
            dms_file.with_user(other).read(["name"])
        with self.assertRaises(AccessError):
            dms_file.with_user(other)._pan_zip_entries()

    def test_variant_file_follows_the_variant(self):
        """The rule of the record, not of the folder."""
        self.app("product.template")
        product = self.env["product.template"].create({"name": "Pump"})
        attachment = self.attach(product.product_variant_id)
        dms_file = self.file_of(attachment)
        reader = self.user("reader", INTERNAL)
        self.assertTrue(dms_file.with_user(reader).has_access("read"))
        self.env["ir.rule"].create(
            {
                "name": "Nobody",
                "model_id": self.env["ir.model"]._get_id("product.product"),
                "domain_force": "[(0, '=', 1)]",
                "global": True,
            }
        )
        self.env.invalidate_all()
        self.assertFalse(dms_file.with_user(reader).has_access("read"))
        self.assertTrue(dms_file.directory_id.with_user(reader).has_access("read"))

    def test_deleted_record(self):
        order = self.purchase()
        dms_file = self.file_of(self.attach(order))
        folder = self.folder_of(order)
        order.button_cancel()
        order.unlink()
        self.assertFalse(dms_file.exists())
        self.assertFalse(folder.exists())

    def test_default_tags(self):
        tag = self.env["dms.tag"].create({"name": "Bought"})
        self.app("purchase.order").tag_ids = tag
        self.assertEqual(self.file_of(self.attach(self.purchase())).tag_ids, tag)

    def test_tags_of_an_app_of_before(self):
        tag = self.env["dms.tag"].create({"name": "Customer"})
        self.app("res.partner").tag_ids = tag
        company = self.company()
        self.setup._pan_folders_for(company, force=True)
        self.assertEqual(self.file_of(self.attach(company)).tag_ids, tag)

    def test_switch_of_an_app_of_before(self):
        storage = self.env["dms.storage"].search([("pan_role", "=", "records")])
        # Demo data of OCA has storages for contacts beside ours.
        self.env["dms.storage"].search([("pan_role", "=", False)]).model_ids = False
        self.app("res.partner", enabled=False)
        self.assertNotIn("res.partner", storage.model_ids.mapped("model"))
        company = self.company("While it is off")
        self.assertFalse(self.folder_of(company))
        self.assertFalse(self.file_of(self.attach(company)))
        self.app("res.partner")
        self.assertIn("res.partner", storage.model_ids.mapped("model"))
        self.assertTrue(self.folder_of(self.company("Now it is on")))

    def test_bring_in_earlier_files(self):
        app = self.app("purchase.order", enabled=False)
        orders = [self.purchase() for _i in range(3)]
        attachments = [self.attach(order) for order in orders]
        app.enabled = True
        self.assertFalse(self.file_of(attachments[0]))
        app.before_state = "busy"
        self.assertTrue(app._pan_bring_batch(limit=2))
        self.assertFalse(self.file_of(attachments[0]))
        self.assertTrue(self.file_of(attachments[2]))
        while app._pan_bring_batch(limit=2):
            pass
        self.assertEqual(app.before_state, "done")
        for order, attachment in zip(orders, attachments, strict=True):
            self.assertEqual(
                self.file_of(attachment).directory_id, self.folder_of(order)
            )
        app.action_pan_bring_earlier()
        self.assertEqual(len(self.file_of(attachments[0])), 1)

    def test_bring_in_needs_the_switch_and_a_manager(self):
        app = self.app("purchase.order", enabled=False)
        with self.assertRaises(UserError):
            app.action_pan_bring_earlier()
        user = self.user("clerk", INTERNAL)
        with self.assertRaises(AccessError):
            app.with_user(user).action_pan_bring_earlier()
        with self.assertRaises(AccessError):
            app.with_user(user).enabled = True

    def test_manager_adds_another_model(self):
        manager = self.user("docs manager", "base.group_user,dms.group_dms_manager")
        Model = self.env["ir.model"]
        app = self.App.with_user(manager).create(
            {"model_id": Model._get_id("res.partner.bank"), "enabled": True}
        )
        self.assertTrue(app.read(["name", "model_id", "directory_id"])[0]["name"])
        account = self.env["res.partner.bank"].create(
            {"acc_number": "NL00TEST", "partner_id": self.vendor.id}
        )
        attachment = self.attach(account)
        self.assertEqual(self.file_of(attachment).directory_id, self.folder_of(account))
        app.unlink()
        self.assertTrue(attachment.exists())

    def test_models_without_a_folder(self):
        for model in ("dms.file", "res.country", "product.product"):
            with self.assertRaises(ValidationError):
                self.App.create({"model_id": self.env["ir.model"]._get_id(model)})

    def test_button(self):
        order = self.purchase()
        attachment = self.attach(order)
        action = order.action_pan_documents()
        files = self.File.search(action["domain"])
        self.assertEqual(files.attachment_id, attachment)
        view = self.env.ref("pan_documents.button_purchase_order")
        self.assertTrue(view.active)
        self.app("purchase.order", enabled=False)
        self.assertFalse(view.active)

    def test_an_existing_database_starts_with_everything_off(self):
        self.env["ir.config_parameter"].set_param(DEFAULTS, False)
        self.App.search([]).unlink()
        made = self.setup._pan_made()
        self.setup._pan_set_made({key for key in made if not key.startswith("app:")})
        self.App._pan_ensure_apps()
        on = self.App.search([("enabled", "=", True)]).mapped("model")
        self.assertEqual(
            set(on), {"res.partner", "project.project", "sale.order", "fsm.order"}
        )

    def test_employees_are_off_in_a_new_database(self):
        self.env["ir.config_parameter"].set_param(DEFAULTS, "1")
        self.App.search([]).unlink()
        made = self.setup._pan_made()
        self.setup._pan_set_made({key for key in made if not key.startswith("app:")})
        self.App._pan_ensure_apps()
        off = self.App.search([("enabled", "=", False)]).mapped("model")
        self.assertIn("hr.employee", off)
        self.assertIn("hr.applicant", off)
        self.assertNotIn("purchase.order", off)

    def test_uninstall_and_install_keep_the_access(self):
        """The columns go; a file of another record than its folder's stays closed."""
        self.app("product.template")
        product = self.env["product.template"].create({"name": "Pump"})
        dms_file = self.file_of(self.attach(product.product_variant_id))
        dms_file.pan_of_model = False
        dms_file.pan_of_id = False
        kept = {"dms.storage": {}, "dms.directory": {}, "dms.access.group": {}}
        _open_again(self.env, {**kept, "inbox_contact": False, "only_for": {}})
        self.assertEqual(dms_file.pan_of_model, "product.product")
        self.assertEqual(dms_file.pan_of_id, product.product_variant_id.id)

    def test_attachment_of_another_app_costs_no_query(self):
        users = self.env["res.users"]
        self.App._pan_on()
        attachment = self.attach(users.browse(self.env.uid))
        self.env.flush_all()
        with self.assertQueryCount(0):
            self.App._pan_file(attachment)


class TestEmployees(AppsCase):
    def setUp(self):
        super().setUp()
        self.require("hr.employee", "Employees")
        self.app("hr.employee")
        self.person = self.user("person", INTERNAL)
        self.colleague = self.user("colleague", INTERNAL)
        self.officer = self.user("officer", f"{INTERNAL},hr.group_hr_user")
        self.system = self.user("system", f"{INTERNAL},base.group_system")
        self.employee = self.env["hr.employee"].create(
            {"name": "Sam Example", "user_id": self.person.id}
        )
        self.dms_file = self.file_of(self.attach(self.employee, "passport.pdf"))

    def test_only_hr(self):
        folder = self.folder_of(self.employee)
        self.assertEqual(folder.name, "Sam Example")
        self.assertTrue(self.dms_file.with_user(self.officer).has_access("read"))
        self.assertTrue(folder.with_user(self.officer).has_access("read"))
        for user in (self.person, self.colleague, self.system):
            Files, Folders = self.File.with_user(user), self.Directory.with_user(user)
            self.assertFalse(Files.search([("name", "=", "passport.pdf")]))
            self.assertFalse(Folders.search([("name", "=", "Sam Example")]))
            self.assertFalse(self.dms_file.with_user(user).has_access("read"))
            root = self.app("hr.employee").directory_id
            self.assertFalse(root.with_user(user).has_access("read"))
