# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64

from odoo.exceptions import AccessError, UserError

from .common import DocumentsCase

INTERNAL = "base.group_user,dms.group_dms_user"


class TestFileActions(DocumentsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Line = cls.env["pan.documents.action"]
        cls.clerk = cls.user(cls, "clerk", INTERNAL)
        cls.company_root = cls.Directory.search([("pan_role", "=", "company")])
        cls.top = cls.Directory.create(
            {"name": "Deals", "parent_id": cls.company_root.id}
        )
        cls.below = cls.Directory.create({"name": "2026", "parent_id": cls.top.id})
        cls.company_root.pan_action_ids = False

    def file(self, name="offer.pdf", folder=None, content=b"x", **values):
        return self.File.create(
            dict(
                values,
                name=name,
                directory_id=(folder or self.below).id,
                content=base64.b64encode(content),
            )
        )

    def server_action(self, code="records.write({'color': 3})", **values):
        action = self.env["ir.actions.server"].create(
            dict(
                {
                    "name": "Color",
                    "model_id": self.env["ir.model"]._get_id("dms.file"),
                    "state": "code",
                    "code": code,
                },
                **values,
            )
        )
        line = self.Line.search([("action_id", "=", action.id)])
        self.assertEqual(len(line), 1)
        return line

    def names(self, files):
        found = files.with_user(self.clerk).pan_file_actions(files.ids)
        return [one["name"] for one in found["actions"]]

    def test_chosen_on_a_folder_above(self):
        line = self.server_action()
        dms_file = self.file()
        self.assertEqual(self.names(dms_file), [])
        self.top.pan_action_ids = line
        self.assertEqual(self.names(dms_file), ["Color"])
        dms_file.with_user(self.clerk).pan_run_action(line.id)
        self.assertEqual(dms_file.color, 3)

    def test_only_what_all_files_have(self):
        self.below.pan_action_ids = self.server_action()
        files = self.file() | self.file("b.pdf", folder=self.top)
        self.assertEqual(self.names(files), [])

    def test_not_one_of_the_folder(self):
        line = self.server_action()
        with self.assertRaises(UserError):
            self.file().with_user(self.clerk).pan_run_action(line.id)

    def test_only_a_manager_chooses(self):
        line = self.server_action()
        with self.assertRaises(AccessError):
            self.top.with_user(self.clerk).pan_action_ids = line

    def test_runs_as_the_user(self):
        code = "env['ir.config_parameter'].set_param('pan.test', '1')"
        line = self.server_action(code)
        self.top.pan_action_ids = line
        dms_file = self.file()
        with self.assertRaises(AccessError):
            dms_file.with_user(self.clerk).pan_run_action(line.id)

    def test_group_of_the_action(self):
        system = self.env.ref("base.group_system")
        line = self.server_action(group_ids=[(6, 0, system.ids)])
        self.top.pan_action_ids = line
        dms_file = self.file()
        self.assertEqual(self.names(dms_file), [])
        with self.assertRaises(AccessError):
            dms_file.with_user(self.clerk).pan_run_action(line.id)

    def test_a_file_the_user_cannot_read(self):
        line = self.server_action()
        self.top.pan_action_ids = line
        group = self.env["dms.access.group"].create({"name": "Board"})
        dms_file = self.file(pan_access_group_ids=[(6, 0, group.ids)])
        with self.assertRaises(AccessError):
            dms_file.with_user(self.clerk).pan_run_action(line.id)
        with self.assertRaises(AccessError):
            self.File.with_user(self.clerk).pan_file_actions(dms_file.ids)

    def test_create_task(self):
        project = self.project("Move")
        line = self.Line.search(
            [("action_id", "=", self.env.ref("pan_documents.action_create_task").id)]
        )
        self.top.pan_action_ids = line
        clerk = self.user("planner", f"{INTERNAL},project.group_project_user")
        files = self.file("plan.pdf") | self.file("map.pdf")
        action = files.with_user(clerk).pan_run_action(line.id)
        wizard = (
            self.env[action["res_model"]]
            .with_user(clerk)
            .with_context(**action["context"])
            .create({"project_id": project.id, "together": False})
        )
        action = wizard.action_create()
        tasks = self.env["project.task"].search(action["domain"])
        self.assertEqual(sorted(tasks.mapped("name")), ["map", "plan"])
        self.assertEqual(tasks.project_id, project)
        for one in files:
            self.assertEqual(one.pan_record_ref._name, "project.task")
            copy = self.env["ir.attachment"].search(
                [
                    ("res_model", "=", "project.task"),
                    ("res_id", "=", one.pan_record_ref.id),
                ]
            )
            self.assertEqual(copy.raw, b"x")
        wizard.together = True
        task = self.env["project.task"].browse(wizard.action_create()["res_id"])
        self.assertEqual(task.name, "plan")
        self.assertEqual(files[0].pan_record_ref.name, "plan")

    def test_create_product(self):
        self.require("product.template", "Products")
        dms_file = self.file("Pump 3.pdf")
        product = self.env["product.template"].browse(
            dms_file.action_pan_create_product()["res_id"]
        )
        self.assertEqual(product.name, "Pump 3")
        self.assertEqual(dms_file.pan_record_ref, product)
        with self.assertRaises(AccessError):
            dms_file.with_user(self.clerk).action_pan_create_product()

    def test_add_to_documents_copies(self):
        partner = self.company()
        attachment = self.env["ir.attachment"].create(
            {
                "name": "a.txt",
                "raw": b"hello",
                "res_model": "res.partner",
                "res_id": partner.id,
            }
        )
        wizard = (
            self.env["pan.documents.add"]
            .with_user(self.clerk)
            .create({"attachment_ids": attachment.ids, "directory_id": self.below.id})
        )
        wizard.action_add()
        wizard.action_add()
        copies = self.below.file_ids
        self.assertEqual(sorted(copies.mapped("name")), ["a(1).txt", "a.txt"])
        self.assertEqual(base64.b64decode(copies[0].content), b"hello")
        self.assertEqual(copies[0].pan_record_ref, partner)
        attachment.unlink()
        self.assertEqual(len(self.below.file_ids), 2)

    def test_add_to_documents_needs_the_attachment(self):
        attachment = self.env["ir.attachment"].create(
            {
                "name": "a.txt",
                "raw": b"hello",
                "res_model": "ir.cron",
                "res_id": self.env.ref("pan_documents.cron_bring_earlier").id,
            }
        )
        Wizard = self.env["pan.documents.add"].with_user(self.clerk)
        with self.assertRaises(AccessError):
            Wizard.create(
                {"attachment_ids": attachment.ids, "directory_id": self.below.id}
            ).action_add()

    def test_add_from_documents(self):
        partner = self.company()
        dms_file = self.file("terms.pdf", content=b"terms")
        clerk = self.user("sender", f"{INTERNAL},base.group_partner_manager")
        mine = dms_file.with_user(clerk)
        made = mine.pan_attach("res.partner", partner.id)
        attachment = self.env["ir.attachment"].browse(made["ids"])
        self.assertEqual(attachment.raw, b"terms")
        self.assertEqual(
            (attachment.res_model, attachment.res_id), ("res.partner", partner.id)
        )
        made = mine.pan_attach("res.partner", partner.id, pending=True)
        attachment = self.env["ir.attachment"].browse(made["ids"])
        self.assertEqual(attachment.res_model, "mail.compose.message")
        message = partner.with_user(clerk).message_post(
            body="Hi", attachment_ids=attachment.ids
        )
        self.assertEqual(message.attachment_ids, attachment)
        self.assertEqual(attachment.res_id, partner.id)
        self.assertIn(str(dms_file.id), mine.pan_links()[0]["url"])

    def test_add_from_documents_needs_both(self):
        group = self.env["dms.access.group"].create({"name": "Board"})
        closed = self.file(pan_access_group_ids=[(6, 0, group.ids)])
        partner = self.company()
        with self.assertRaises(AccessError):
            closed.with_user(self.clerk).pan_attach("res.partner", partner.id)
        with self.assertRaises(AccessError):
            closed.with_user(self.clerk).pan_links()
        with self.assertRaises(AccessError):
            self.file("b.pdf").with_user(self.clerk).pan_attach("res.company", 1)

    def test_automation_when_a_file_arrives(self):
        """Odoo's own Automation Rules do this; nothing of ours is needed."""
        if "base.automation" not in self.env:
            self.skipTest("Automation Rules is not installed")
        tag = self.env["dms.tag"].create({"name": "New"})
        model = self.env["ir.model"]._get("dms.file")
        self.env["base.automation"].create(
            {
                "name": "Tag what arrives",
                "model_id": model.id,
                "trigger": "on_create_or_write",
                "filter_domain": f"[('directory_id', '=', {self.below.id})]",
                "trigger_field_ids": [
                    (
                        6,
                        0,
                        self.env["ir.model.fields"]
                        ._get("dms.file", "directory_id")
                        .ids,
                    )
                ],
                "action_server_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Tag",
                            "model_id": model.id,
                            "state": "code",
                            "code": f"records.write({{'tag_ids': [(4, {tag.id})]}})",
                        },
                    )
                ],
            }
        )
        self.assertEqual(self.file().tag_ids, tag)
        moved = self.file("b.pdf", folder=self.top)
        self.assertFalse(moved.tag_ids)
        moved.directory_id = self.below
        self.assertEqual(moved.tag_ids, tag)
