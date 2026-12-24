# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class DocumentsCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Directory = cls.env["dms.directory"]
        cls.File = cls.env["dms.file"]
        cls.setup = cls.env["pan.documents.setup"]

    def folder(self, role):
        return self.Directory.search([("pan_role", "=", role)])

    def folder_of(self, record):
        return self.setup._pan_folder_of(record)

    def require(self, model, app):
        # tools/ci_test.sh installs every app and fails on this reason.
        if model not in self.env:
            self.skipTest(f"pan_documents: {app} is not installed")

    def user(self, login, groups):
        return new_test_user(self.env, login=login, groups=groups)

    def company(self, name="Acme Trading"):
        return self.env["res.partner"].create({"name": name, "is_company": True})

    def project(self, name="Warehouse move", **values):
        self.require("project.project", "Project")
        return self.env["project.project"].create(dict(values, name=name))

    def order(self, partner=None, **values):
        self.require("sale.order", "Sales")
        partner = partner or self.company("Order customer")
        return self.env["sale.order"].create(dict(values, partner_id=partner.id))

    def work_order(self, partner=None, **values):
        self.require("fsm.order", "Field Service")
        partner = partner or self.company("Boiler customer")
        location = self.env["fsm.location"].create(
            {"name": partner.name, "owner_id": partner.id}
        )
        return self.env["fsm.order"].create(dict(values, location_id=location.id))
