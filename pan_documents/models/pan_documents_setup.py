# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The setup a small company expects on install, kept in place afterwards.

Two dms storages, because dms allows nothing else:

- **Company** (filestore): the root folder `Company` with `Inbox` (the
  documents@ mail alias) and `Purchases`. Who may read and change it is
  decided by two dms access groups, Documents user and Documents manager.
- **Records** (attachment storage): one root per app, `Customers`, `Projects`
  and `Sales`, and under it a folder per record. A file there *is* the
  record's chatter attachment (dms links the `ir.attachment`, it does not
  copy it), and whoever can read the record can read the file.

dms requires every folder in an attachment storage to belong to a record,
which is why the record folders cannot live under the Company root.

Nothing here has an xml id of this module except the Documents buttons:
storages and folders hold the customer's files and belong to dms, so
uninstalling this module must not delete them.
"""

import logging

from odoo import api, models
from odoo.addons.dms.tools.file import unique_name

_logger = logging.getLogger(__name__)

# model -> the root folder its records go into, and which records get one
# the moment they are created. Others get theirs with their first file.
RECORD_FOLDERS = {
    "res.partner": {
        "role": "customers",
        "name": "Customers",
        "domain": [("is_company", "=", True)],
        "form": "base.view_partner_form",
    },
    "project.project": {
        "role": "projects",
        "name": "Projects",
        "domain": [],
        "form": "project.edit_project",
    },
    "sale.order": {
        "role": "sales",
        "name": "Sales",
        "domain": [],
        "form": "sale.view_order_form",
    },
}

COMPANY_FOLDERS = [("inbox", "Inbox"), ("purchases", "Purchases")]
ALIAS_NAME = "documents"

BUTTON_ARCH = """<data>
    <xpath expr="//div[@name='button_box']" position="inside">
        <button name="action_pan_documents" type="object" class="oe_stat_button"
                icon="fa-folder-open" string="Documents" groups="base.group_user"/>
    </xpath>
</data>"""


class PanDocumentsSetup(models.AbstractModel):
    _name = "pan.documents.setup"
    _description = "Documents Pro setup"

    def _register_hook(self):
        super()._register_hook()
        if self.env.cr.readonly:
            return
        try:
            with self.env.cr.savepoint():
                self.sudo()._pan_ensure()
        except Exception:
            # Loud, but a folder that could not be made must not stop Odoo.
            _logger.exception("Documents Pro: the setup could not be completed")

    # ------------------------------------------------------------------
    # The setup
    # ------------------------------------------------------------------

    @api.model
    def _pan_available(self):
        """The record models of RECORD_FOLDERS whose app is installed."""
        return [model for model in RECORD_FOLDERS if self.env.get(model) is not None]

    @api.model
    def _pan_ensure(self):
        """Create whatever is missing. Safe to call any number of times."""
        groups = self._pan_ensure_access_groups()
        company_root = self._pan_ensure_company(groups)
        self._pan_ensure_inbox_alias(company_root)
        self._pan_ensure_records()
        self._pan_ensure_buttons()
        self._pan_onboarding_done()

    @api.model
    def _pan_storage(self, role, name, values):
        Storage = self.env["dms.storage"].sudo()
        storage = Storage.search([("pan_role", "=", role)], limit=1)
        if not storage:
            storage = Storage.create(dict(values, name=name, pan_role=role))
        return storage

    @api.model
    def _pan_ensure_access_groups(self):
        Group = self.env["dms.access.group"].sudo()
        specs = [
            ("user", "Documents user", "dms.group_dms_user", False),
            ("manager", "Documents manager", "dms.group_dms_manager", True),
        ]
        groups = Group.browse()
        for role, name, res_group, unlink in specs:
            group = Group.search([("pan_role", "=", role)], limit=1)
            if not group:
                group = Group.search([("name", "=", name)], limit=1)
                values = {
                    "pan_role": role,
                    "perm_create": True,
                    "perm_write": True,
                    "perm_unlink": unlink,
                    "group_ids": [(4, self.env.ref(res_group).id)],
                }
                if group:
                    group.write(values)
                else:
                    group = Group.create(
                        dict(values, name=name, explicit_user_ids=[(5, 0, 0)])
                    )
            groups |= group
        return groups

    @api.model
    def _pan_ensure_company(self, groups):
        Directory = self.env["dms.directory"].sudo()
        storage = self._pan_storage(
            "company", "Company", {"save_type": "file", "company_id": False}
        )
        root = Directory.search([("pan_role", "=", "company")], limit=1)
        if not root:
            root = Directory.create(
                {
                    "name": "Company",
                    "is_root_directory": True,
                    "storage_id": storage.id,
                    "pan_role": "company",
                    "group_ids": [(6, 0, groups.ids)],
                }
            )
        for role, name in COMPANY_FOLDERS:
            if not Directory.search([("pan_role", "=", role)], limit=1):
                names = root.child_directory_ids.mapped("name")
                Directory.create(
                    {
                        "name": unique_name(name, names),
                        "parent_id": root.id,
                        "pan_role": role,
                    }
                )
        return root

    @api.model
    def _pan_ensure_inbox_alias(self, company_root):
        inbox = self.env["dms.directory"].sudo().search([("pan_role", "=", "inbox")])
        if not inbox or inbox.alias_name:
            return
        alias_domain = inbox.alias_id.alias_domain_id
        taken = (
            self.env["mail.alias"]
            .sudo()
            .search_count(
                [
                    ("alias_name", "=", ALIAS_NAME),
                    ("alias_domain_id", "=", alias_domain.id),
                ]
            )
        )
        if taken:
            _logger.warning(
                "Documents Pro: the address %s is taken, the Inbox has no address",
                ALIAS_NAME,
            )
            return
        inbox.write(
            {
                "alias_name": ALIAS_NAME,
                "alias_process": "files",
                "alias_contact": "partners",
            }
        )

    @api.model
    def _pan_ensure_records(self):
        available = self._pan_available()
        storage = self._pan_storage(
            "records",
            "Records",
            {
                "save_type": "attachment",
                "company_id": False,
                "inherit_access_from_parent_record": True,
                "include_message_attachments": True,
            },
        )
        IrModel = self.env["ir.model"].sudo()
        models_wanted = IrModel.search([("model", "in", available)])
        missing = models_wanted - storage.model_ids
        if missing:
            storage.write({"model_ids": [(4, m.id) for m in missing]})
        Directory = self.env["dms.directory"].sudo()
        for model in available:
            spec = RECORD_FOLDERS[model]
            if Directory.search([("pan_role", "=", spec["role"])], limit=1):
                continue
            names = storage.root_directory_ids.mapped("name")
            Directory.create(
                {
                    "name": unique_name(spec["name"], names),
                    "is_root_directory": True,
                    "storage_id": storage.id,
                    "model_id": IrModel._get_id(model),
                    "res_model": model,
                    "pan_role": spec["role"],
                }
            )

    @api.model
    def _pan_ensure_buttons(self):
        """A Documents button on the form of every app that is installed.

        A view per app, made here rather than in XML so that Sales and
        Project stay optional. Each carries an xml id of this module, so an
        uninstall removes it.
        """
        View = self.env["ir.ui.view"].sudo()
        for model in self._pan_available():
            form = self.env.ref(RECORD_FOLDERS[model]["form"], raise_if_not_found=False)
            xml_id = f"pan_documents.button_{model.replace('.', '_')}"
            if not form or self.env.ref(xml_id, raise_if_not_found=False):
                continue
            view = View.create(
                {
                    "name": f"{model}.form.pan_documents",
                    "model": model,
                    "inherit_id": form.id,
                    "arch_db": BUTTON_ARCH,
                    "priority": 90,
                }
            )
            self.env["ir.model.data"]._update_xmlids(
                [{"xml_id": xml_id, "record": view, "noupdate": True}]
            )

    @api.model
    def _pan_onboarding_done(self):
        """dms asks a new user to create a storage, a folder and a file."""
        steps = (
            "documents_onboarding_state",
            "documents_onboarding_storage_state",
            "documents_onboarding_directory_state",
            "documents_onboarding_file_state",
        )
        companies = self.env["res.company"].sudo().search([])
        for step in steps:
            companies.filtered(lambda c, s=step: c[s] == "not_done").write(
                {step: "done"}
            )

    # ------------------------------------------------------------------
    # A folder per record
    # ------------------------------------------------------------------

    @api.model
    def _pan_folder_of(self, record):
        root = self._pan_root(record._name)
        if not root:
            return self.env["dms.directory"]
        return (
            self.env["dms.directory"]
            .sudo()
            .search(
                [
                    ("storage_id", "=", root.storage_id.id),
                    ("res_model", "=", record._name),
                    ("res_id", "=", record.id),
                ],
                limit=1,
            )
        )

    @api.model
    def _pan_root(self, model):
        spec = RECORD_FOLDERS.get(model)
        if not spec:
            return self.env["dms.directory"]
        return (
            self.env["dms.directory"]
            .sudo()
            .search([("pan_role", "=", spec["role"])], limit=1)
        )

    @api.model
    def _pan_folders_for(self, records, force=False):
        """Make the folder of each record that has none.

        Without `force`, only the records the model's domain selects (a
        partner only when it is a company).
        """
        root = self._pan_root(records._name)
        if not root or not records:
            return self.env["dms.directory"]
        records = records.sudo()
        domain = RECORD_FOLDERS[records._name]["domain"]
        if domain and not force:
            records = records.filtered_domain(domain)
        Directory = self.env["dms.directory"].sudo()
        existing = Directory.search(
            [
                ("storage_id", "=", root.storage_id.id),
                ("res_model", "=", records._name),
                ("res_id", "in", records.ids),
            ]
        )
        have = set(existing.mapped("res_id"))
        names = root.child_directory_ids.mapped("name")
        vals_list = []
        for record in records:
            if record.id in have:
                continue
            name = unique_name(
                record.display_name or f"{records._description} {record.id}", names
            )
            names.append(name)
            vals_list.append(
                {
                    "name": name,
                    "parent_id": root.id,
                    "model_id": root.model_id.id,
                    "res_model": record._name,
                    "res_id": record.id,
                }
            )
        if not vals_list:
            return existing
        return existing | Directory.with_context(check_name=False).create(vals_list)
