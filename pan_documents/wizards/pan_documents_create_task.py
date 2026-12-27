# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class PanDocumentsCreateTask(models.TransientModel):
    _name = "pan.documents.create.task"
    _inherit = "pan.documents.window"
    _description = "Create a task from files"

    file_ids = fields.Many2many("dms.file", string="Files", readonly=True)
    # Project is optional, so no many2one to it.
    project_model = fields.Char(default="project.project", readonly=True)
    project_id = fields.Many2oneReference(string="Project", model_field="project_model")
    together = fields.Boolean(string="One task for all files", default=True)
    file_count = fields.Integer(compute="_compute_file_count")

    def _compute_file_count(self):
        for wizard in self:
            wizard.file_count = len(wizard.file_ids)

    def action_create(self):
        self.ensure_one()
        files = self.file_ids
        files._pan_needs("project.task")
        project = self.env["project.project"].browse(self.project_id or [])
        project.check_access("read")
        return files._pan_make(
            "project.task",
            [files] if self.together else files,
            lambda some: {
                "name": some[:1]._pan_stem(),
                "project_id": project.id,
                **(
                    {"partner_id": some.pan_partner_id.id}
                    if len(some.pan_partner_id) == 1
                    else {}
                ),
            },
        )
