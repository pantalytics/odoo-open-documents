# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Actions on files, one press. A manager chooses on a folder which ones show for
the files in it and below it. An action is a server action on files: ours, or one an
administrator made. It runs as the user."""

import base64
import os

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

# Server actions of apps that are optional here: (model, xml id, group, code)
OPTIONAL = [
    (
        "project.task",
        "action_create_task",
        "project.group_project_user",
        "action = records.action_pan_create_task()",
    ),
    (
        "crm.lead",
        "action_create_lead",
        "sales_team.group_sale_salesman",
        "action = records.action_pan_create_lead()",
    ),
    (
        "product.template",
        "action_create_product",
        "product.group_product_manager",
        "action = records.action_pan_create_product()",
    ),
]
MIGRATE = "dms.action_dms_attachment_migrate"


class PanDocumentsAction(models.Model):
    """A server action a folder can have. A manager of Documents has no access to
    server actions, whose code can be anything, so there is a line for each."""

    _name = "pan.documents.action"
    _description = "Action on files"
    _order = "sequence, id"

    sequence = fields.Integer(default=10)
    action_id = fields.Many2one(
        "ir.actions.server", required=True, ondelete="cascade", index=True
    )
    name = fields.Char(related="action_id.name")

    _action_unique = models.Constraint("UNIQUE(action_id)", "One line per action.")

    @api.model
    def _pan_sync(self, actions=None):
        """A line for each server action on files."""
        Action = self.env["ir.actions.server"].sudo()
        domain = [
            ("model_id.model", "=", "dms.file"),
            ("usage", "=", "ir_actions_server"),
            ("parent_id", "=", False),
        ]
        if actions is not None:
            domain.append(("id", "in", actions.ids))
        # Not for a folder: it moves the content of files to another storage.
        migrate = self.env.ref(MIGRATE, raise_if_not_found=False)
        if migrate:
            domain.append(("id", "!=", migrate.id))
            self.sudo().search([("action_id", "=", migrate.id)]).unlink()
        there = self.sudo().search([]).action_id
        self.sudo().create(
            [{"action_id": one.id} for one in Action.search(domain) - there]
        )

    @api.model
    def _pan_ensure_actions(self):
        Setup = self.env["pan.documents.setup"]
        Action = self.env["ir.actions.server"].sudo()
        _ = self.with_context(lang="en_US").env._
        names = {
            "action_create_task": _("Create Task"),
            "action_create_lead": _("Create Lead"),
            "action_create_product": _("Create Product"),
        }
        made = Action
        for model, name, group, code in OPTIONAL:
            xml_id = f"pan_documents.{name}"
            action = self.env.ref(xml_id, raise_if_not_found=False)
            if self.env.get(model) is None:
                if action:
                    action.sudo().unlink()
                keys = Setup._pan_made()
                if f"action:{name}" in keys:
                    Setup._pan_set_made(keys - {f"action:{name}"})
                continue
            if not Setup._pan_once(f"action:{name}") or action:
                continue
            group = self.env.ref(group, raise_if_not_found=False)
            action = Action.create(
                {
                    "name": names[name],
                    "model_id": self.env["ir.model"]._get_id("dms.file"),
                    "state": "code",
                    "code": code,
                    "group_ids": [Command.set(group.ids if group else [])],
                }
            )
            self.env["ir.model.data"].sudo()._update_xmlids(
                [{"xml_id": xml_id, "record": action, "noupdate": True}]
            )
            made |= action
        if made:
            self.env.ref("base.module_pan_documents").sudo()._update_translations()
        self._pan_sync()
        if made and self.env["pan.documents.app"]._pan_is_new():
            company = self.env["dms.directory"].sudo()
            company = company.search([("pan_role", "=", "company")], limit=1)
            company.pan_action_ids |= self.sudo().search(
                [("action_id", "in", made.ids)]
            )


class IrActionsServer(models.Model):
    _inherit = "ir.actions.server"

    @api.model_create_multi
    def create(self, vals_list):
        actions = super().create(vals_list)
        on_files = actions.filtered(lambda a: a.sudo().model_id.model == "dms.file")
        if on_files:
            self.env["pan.documents.action"]._pan_sync(on_files)
        return actions


class DmsDirectory(models.Model):
    _inherit = "dms.directory"

    pan_action_ids = fields.Many2many(
        "pan.documents.action",
        string="Actions",
        help="These show for the files in this folder and in the folders below it.",
    )

    def _pan_actions(self):
        """Of this folder and the folders above it, its own first."""
        folder = self.sudo()
        actions = self.env["pan.documents.action"].sudo()
        while folder:
            actions |= folder.pan_action_ids
            folder = folder.parent_id
        return actions


class DmsFile(models.Model):
    _inherit = "dms.file"

    @api.model
    def pan_file_actions(self, ids):
        """What the screen shows for these files."""
        files = self.browse(ids).exists()
        files.check_access("read")
        if not files:
            return {"actions": [], "pdf": False}
        mine = self.env.user.all_group_ids
        actions = files._pan_folder_actions().filtered(
            lambda a: not a.action_id.group_ids or a.action_id.group_ids & mine
        )
        return {
            "actions": [{"id": a.id, "name": a.name} for a in actions],
            "pdf": all(kind == "application/pdf" for kind in files.mapped("mimetype"))
            and all(
                one._pan_may_add()
                for one in files.sudo().directory_id.sudo(self.env.su)
            ),
        }

    def _pan_folder_actions(self):
        """The actions all of these files have."""
        actions = None
        for folder in self.sudo().directory_id:
            of_folder = folder._pan_actions()
            actions = of_folder if actions is None else actions & of_folder
        return actions or self.env["pan.documents.action"].sudo()

    def pan_run_action(self, action_id):
        """Run an action of the folder, as the user."""
        self.check_access("read")
        line = self._pan_folder_actions().filtered(lambda a: a.id == action_id)
        if not line:
            raise UserError(
                self.env._("This action is not one of the folder of these files.")
            )
        files = self._pan_run_on()
        action = line.action_id
        if action.model_id.model != self._name:
            raise UserError(self.env._("This action is not for files."))
        if action.state != "code":
            # Odoo writes what other actions change as superuser.
            files.check_access("write")
        context = {
            "active_model": self._name,
            "active_ids": files.ids,
            "active_id": files.ids[0] if len(files) == 1 else False,
        }
        return (
            self.env["ir.actions.server"]
            .browse(action.id)
            .with_context(**context)
            .run()
        )

    def _pan_run_on(self):
        """The files an action gets."""
        return self

    # -- what our actions make ---------------------------------------------

    def _pan_stem(self):
        stem, extension = os.path.splitext(self.name)
        return stem if stem and len(extension) <= 10 else self.name

    def _pan_copies_for(self, record=None):
        """An attachment per file with its content, of `record` or of nobody yet."""
        vals_list = [
            {
                "name": one.name,
                "raw": one._pan_bytes(),
                "mimetype": one.mimetype,
                "res_model": record._name if record else False,
                "res_id": record.id if record else 0,
            }
            for one in self
            if not one.pan_url
        ]
        return self.env["ir.attachment"].create(vals_list)

    def _pan_link_to(self, record):
        """The file says what it is about, unless it says something else already
        or this user may not change it."""
        for one in self:
            ref = one.sudo().pan_record_ref
            if (not ref or not ref.exists()) and one.has_access("write"):
                one.pan_record_ref = f"{record._name},{record.id}"

    def _pan_make(self, model, groups, values):
        """A record per group of files, with a copy of them. Opens what was made."""
        self.check_access("read")
        records = self.env[model]
        for files in groups:
            record = records.create(values(files))
            files._pan_copies_for(record)
            files._pan_link_to(record)
            records |= record
        return self._pan_opens(records)

    @api.model
    def _pan_opens(self, records):
        action = {
            "type": "ir.actions.act_window",
            "name": records._description,
            "res_model": records._name,
            "views": [(False, "form")],
            "res_id": records.id if len(records) == 1 else False,
        }
        if len(records) != 1:
            action["views"] = [(False, "list"), (False, "form")]
            action["domain"] = [("id", "in", records.ids)]
        return action

    def _pan_needs(self, model):
        if self.env.get(model) is None:
            raise UserError(self.env._("The app for this action is not installed."))
        self.env[model].check_access("create")

    def action_pan_create_task(self):
        self._pan_needs("project.task")
        self.check_access("read")
        folders = self.sudo().directory_id
        project = False
        if len(folders) == 1 and folders.res_model == "project.project":
            project = folders.res_id
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Create Task"),
            "res_model": "pan.documents.create.task",
            "views": [(False, "form")],
            "target": "new",
            "context": {
                "default_file_ids": self.ids,
                "default_project_id": project,
            },
        }

    def action_pan_create_lead(self):
        self._pan_needs("crm.lead")
        return self._pan_make(
            "crm.lead",
            self,
            lambda one: {
                "name": one._pan_stem(),
                "partner_id": one.pan_partner_id.id,
                "type": "opportunity",
            },
        )

    def action_pan_create_product(self):
        self._pan_needs("product.template")

        def values(one):
            values = {"name": one._pan_stem()}
            if (one.mimetype or "").startswith("image/"):
                values["image_1920"] = one.sudo().image_1920
            return values

        return self._pan_make("product.template", self, values)

    def _pan_bytes(self):
        """The content, read as the user: `content` says what they may see."""
        self.ensure_one()
        return base64.b64decode(self.with_context(bin_size=False).content or b"")
