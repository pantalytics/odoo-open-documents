# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The setup a small company expects on install, kept in place afterwards.

Two dms storages, because dms allows nothing else:

- **Company** (filestore): the root folder `Company` with `Inbox` (the
  documents@ mail alias) and `Purchases`. Who may read and change it is
  decided by two dms access groups, Documents user and Documents manager.
- **Customers and projects** (attachment storage, `pan_role` "records"):
  one root per app, `Customers`, `Projects`, `Sales` and `Work Orders`, and
  under it a folder per record. A file there *is* the
  record's chatter attachment (dms links the `ir.attachment`, it does not
  copy it), and whoever can read the record can read the file.

dms requires every folder in an attachment storage to belong to a record,
which is why the record folders cannot live under the Company root.

Nothing here has an xml id of this module except the Documents buttons:
storages and folders hold the customer's files and belong to dms, so
uninstalling this module must not delete them.
"""

import logging
import os
import re

from odoo import api, models
from odoo.addons.dms.tools.file import unique_name
from odoo.fields import Domain
from odoo.tools import SQL

from .languages import office

_logger = logging.getLogger(__name__)

# model -> the root folder its records go into, and which records get one
# up front (`domain`), at create or when a `trigger` field is written. Others
# get theirs with their first file. Writing a `names` field renames the
# folder after the record.
RECORD_FOLDERS = {
    "res.partner": {
        "role": "customers",
        "domain": [("is_company", "=", True)],
        "names": {"name"},
        "form": "base.view_partner_form",
    },
    "project.project": {
        "role": "projects",
        "domain": [],
        "names": {"name"},
        "form": "project.edit_project",
    },
    "sale.order": {
        "role": "sales",
        # A quotation is cheap and often thrown away (a website cart is
        # one); the folder comes with the confirmation.
        "domain": [("state", "=", "sale")],
        "trigger": {"state"},
        "names": {"name"},
        "form": "sale.view_order_form",
    },
    "fsm.order": {
        "role": "work_orders",
        # None up front: most orders have a file only when they are done, the
        # signed report.
        "domain": [(0, "=", 1)],
        "names": {"name", "pan_title"},
        "form": "fieldservice.fsm_order_form",
    },
}
RECORDS_STORAGE_NAME = "Customers and projects"
SUFFIX = re.compile(r"\(\d+\)$")

COMPANY_FOLDERS = [("inbox", "Inbox"), ("purchases", "Purchases")]
ALIAS_NAME = "documents"
MADE = "pan_documents.made"  # what the setup made once: see _pan_once

BUTTON_ARCH = """<data>
    <xpath expr="//div[@name='button_box']" position="inside">
        <button name="action_pan_documents" type="object" class="oe_stat_button"
                icon="fa-folder-open" string="Documents" groups="dms.group_dms_user"/>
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
    def _pan_once(self, key):
        """True the first time only. What someone deletes afterwards stays
        deleted: the setup runs on every start and would bring it back."""
        made = self._pan_made()
        if key in made:
            return False
        self._pan_set_made(made | {key})
        return True

    @api.model
    def _pan_made(self):
        params = self.env["ir.config_parameter"].sudo()
        return set(filter(None, (params.get_param(MADE) or "").split(",")))

    @api.model
    def _pan_set_made(self, made):
        value = ",".join(sorted(made))
        self.env["ir.config_parameter"].sudo().set_param(MADE, value)

    @api.model
    def _pan_forget_uninstalled(self):
        """An app that comes back after an uninstall gets its folder again."""
        made = self._pan_made()
        gone = {
            f"{kind}:{model}"
            for kind in ("root", "button")
            for model in set(RECORD_FOLDERS) - set(self._pan_available())
        }
        if made & gone:
            self._pan_set_made(made - gone)
            self._pan_drop_empty_folders()

    @api.model
    def _pan_drop_empty_folders(self):
        """The folders of the records of an app that is uninstalled. Odoo deleted
        the records with their attachments, and once the app is back their ids
        belong to other records."""
        folders = (
            self.env["dms.directory"]
            .sudo()
            .search(
                [
                    ("storage_id.pan_role", "=", "records"),
                    ("res_id", "!=", False),
                    # Odoo took the model away: its code is not merely missing.
                    ("model_id", "=", False),
                ]
            )
        )
        missing = [m for m in RECORD_FOLDERS if m not in self._pan_available()]
        folders = folders.filtered(
            lambda f: f.res_model in missing or f.res_model not in self.env
        )
        inside = folders.with_context(active_test=False)
        inside.filtered(lambda f: not f.file_ids and not f.child_directory_ids).unlink()

    @api.model
    def _pan_ensure(self):
        """Make what was not made before. Safe to call any number of times."""
        self._pan_forget_uninstalled()
        groups = self._pan_ensure_access_groups()
        self._pan_ensure_company(groups)
        self._pan_ensure_inbox_alias()
        self._pan_ensure_records()
        self._pan_ensure_buttons()
        self.env["pan.documents.app"]._pan_ensure_apps()
        self.env["pan.documents.action"]._pan_ensure_actions()
        self._pan_onboarding_done()

    @api.model
    def _pan_names(self):
        """What the setup makes, in the language of the office: a folder has one name
        for everybody. What is there keeps its name, and next to folders that were
        made in English a new one is English too."""
        return self._pan_names_in(self._pan_words_of_folders())

    @api.model
    def _pan_words_of_folders(self):
        """The environment whose language the names of folders are in."""
        words = {"own": office(self.env), "en": self.with_context(lang="en_US").env}
        own, english = (self._pan_names_in(env) for env in words.values())
        there = self.env["dms.directory"].sudo().search([("pan_role", "!=", False)])
        kept = any(own[f.pan_role] != english[f.pan_role] == f.name for f in there)
        return words["en" if kept else "own"]

    @api.model
    def _pan_names_in(self, env):
        _ = env._
        return {
            "company": _("Company"),
            "inbox": _("Inbox"),
            "purchases": _("Purchases"),
            "records": _("Customers and projects"),
            "customers": _("Customers"),
            "projects": _("Projects"),
            "sales": _("Sales"),
            "work_orders": _("Work Orders"),
        }

    @api.model
    def _pan_name_access_groups(self):
        """An access group has a name per language. Ours get theirs in every language
        here, except one that somebody named."""
        Group = self.env["dms.access.group"].sudo()
        ours = Group.search([("pan_role", "!=", False)])
        for lang, _name in self.env["res.lang"].get_installed():
            _ = self.with_context(lang=lang).env._
            names = {
                "user": ("Documents user", _("Documents user")),
                "manager": ("Documents manager", _("Documents manager")),
            }
            for group in ours.with_context(lang=lang):
                english = group.with_context(lang="en_US").name
                shipped, name = names[group.pan_role]
                if english == shipped == group.name != name:
                    group.name = name

    @api.model
    def _pan_storage(self, role, values):
        Storage = self.env["dms.storage"].sudo()
        storage = Storage.search([("pan_role", "=", role)], limit=1)
        if self._pan_once(f"storage:{role}") and not storage:
            name = self._pan_names()[role]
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
            if self._pan_once(f"group:{role}") and not group:
                # Only a group we made is ours. One the customer named the
                # same way is left as it is, and ours gets another name.
                taken = Group.search([("name", "=like", f"{name}%")]).mapped("name")
                if name in taken:
                    _logger.warning(
                        "Documents Pro: an access group %r exists already and "
                        "is left alone",
                        name,
                    )
                group = Group.create(
                    {
                        "name": unique_name(name, taken),
                        "pan_role": role,
                        "perm_create": True,
                        "perm_write": True,
                        "perm_unlink": unlink,
                        "group_ids": [(4, self.env.ref(res_group).id)],
                        "explicit_user_ids": [(5, 0, 0)],
                    }
                )
            groups |= group
        self._pan_name_access_groups()
        return groups

    @api.model
    def _pan_ensure_company(self, groups):
        Directory = self.env["dms.directory"].sudo()
        storage = self._pan_storage(
            "company", {"save_type": "file", "company_id": False}
        )
        root = Directory.search([("pan_role", "=", "company")], limit=1)
        if self._pan_once("folder:company") and storage and not root:
            root = Directory.create(
                {
                    "name": self._pan_names()["company"],
                    "is_root_directory": True,
                    "storage_id": storage.id,
                    "pan_role": "company",
                    "group_ids": [(6, 0, groups.ids)],
                }
            )
        for role, _english in COMPANY_FOLDERS:
            there = Directory.search([("pan_role", "=", role)], limit=1)
            if self._pan_once(f"folder:{role}") and root and not there:
                names = root.child_directory_ids.mapped("name")
                Directory.create(
                    {
                        "name": unique_name(self._pan_names()[role], names),
                        "parent_id": root.id,
                        "pan_role": role,
                    }
                )

    @api.model
    def _pan_ensure_inbox_alias(self):
        inbox = (
            self.env["dms.directory"]
            .sudo()
            .search([("pan_role", "=", "inbox")], limit=1)
        )
        if not self._pan_once("alias:inbox") or not inbox or inbox.alias_name:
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
                # Known contacts, and of those only colleagues: see
                # dms.directory._alias_get_error.
                "alias_contact": "partners",
            }
        )

    @api.model
    def _pan_ensure_records(self):
        available = self._pan_available()
        # An app that was away took its model out of the folders it left, and no
        # folder can be made below one without.
        IrModel = self.env["ir.model"].sudo()
        Directory = self.env["dms.directory"].sudo()
        for model in available:
            left = [("res_model", "=", model), ("model_id", "=", False)]
            Directory.search(left).write({"model_id": IrModel._get_id(model)})
        storage = self._pan_storage(
            "records",
            {
                "save_type": "attachment",
                "company_id": False,
                "inherit_access_from_parent_record": True,
                "include_message_attachments": True,
            },
        )
        available = [model for model in available if self._pan_once(f"root:{model}")]
        if not storage or not available:
            return
        models_wanted = IrModel.search([("model", "in", available)])
        missing = models_wanted - storage.model_ids
        if missing:
            storage.write({"model_ids": [(4, m.id) for m in missing]})
        for model in available:
            spec = RECORD_FOLDERS[model]
            if Directory.search([("pan_role", "=", spec["role"])], limit=1):
                continue
            names = storage.root_directory_ids.mapped("name")
            Directory.create(
                {
                    "name": unique_name(self._pan_names()[spec["role"]], names),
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
        made = View.browse()
        for model in self._pan_available():
            form = self.env.ref(RECORD_FOLDERS[model]["form"], raise_if_not_found=False)
            xml_id = f"pan_documents.button_{model.replace('.', '_')}"
            if not form or not self._pan_once(f"button:{model}"):
                continue
            if self.env.ref(xml_id, raise_if_not_found=False):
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
            made |= view
        if made:
            # Our texts were loaded before these were there.
            self.env.ref("base.module_pan_documents").sudo()._update_translations()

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
            return self.env["pan.documents.app"]._pan_root(model)
        return (
            self.env["dms.directory"]
            .sudo()
            .search([("pan_role", "=", spec["role"])], limit=1)
        )

    @api.model
    def _pan_one_at_a_time(self, record):
        """Two people who press Documents together make one folder: the second
        transaction writes a row the first changed, so Odoo runs it again."""
        self.env.cr.execute(
            SQL(
                "UPDATE %(table)s SET id = id WHERE id = %(id)s",
                table=SQL.identifier(record._table),
                id=record.id,
            )
        )

    @api.model
    def _pan_plain(self, records):
        """These without what a screen asks of their names: on a quotation the name
        of a customer has the address below it."""
        kept = ("lang", "tz", "allowed_company_ids", "attaching_to_record")
        context = self.env.context
        return records.with_context({k: context[k] for k in kept if k in context})

    @api.model
    def _pan_folders_for(self, records, force=False):
        """Make the folder of each record that has none.

        Without `force`, only the records the model's domain selects (a
        partner only when it is a company).
        """
        root = self._pan_root(records._name)
        if not root or not records:
            return self.env["dms.directory"]
        records = self._pan_plain(records.sudo())
        domain = RECORD_FOLDERS.get(records._name, {}).get("domain")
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
        todo = records.filtered(lambda r: r.id not in have)
        label = self.env["pan.documents.app"]._pan_label
        wanted = {r: label(r) or f"{r._description} {r.id}" for r in todo}
        names = self._pan_taken_names(root, wanted.values())
        vals_list = []
        for record in todo:
            name = unique_name(wanted[record], names)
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
        # No "Directory created" message and no follower per folder: the
        # folder is bookkeeping, and both cost a write per record.
        quiet = Directory.with_context(
            check_name=False,
            mail_create_nolog=True,
            mail_create_nosubscribe=True,
            tracking_disable=True,
        )
        return existing | quiet.create(vals_list)

    @api.model
    def _pan_clean_name(self, name, default):
        """A name dms accepts: one path part, not too long, its extension kept."""
        name = (name or "").replace("\0", "").replace("/", "-").strip()
        stem, extension = os.path.splitext(name)
        if len(extension.encode()) > 20:
            stem, extension = name, ""
        while len((stem + extension).encode()) > 200:
            stem = stem[:-10]
        name = stem + extension
        return default if name in ("", ".", "..") else name

    @api.model
    def _pan_file_attachments(self, record, folder):
        """Files the record had before it had a folder: attached before this
        app was installed, or in the database this one was migrated from."""
        attachments = (
            self.env["ir.attachment"]
            .sudo()
            .search(
                [
                    ("res_model", "=", record._name),
                    ("res_id", "=", record.id),
                    ("pan_left_documents", "!=", True),
                ]
            )
        )
        files = self.env["dms.file"].sudo().with_context(active_test=False)
        have = files.search([("directory_id", "in", folder.ids)])
        missing = (attachments - have.attachment_id).filtered(
            lambda a: not files._pan_not_taken(a.name, a.file_size, a.mimetype)
        )
        if not missing or not folder:
            return
        self._pan_one_at_a_time(folder[:1])
        files.with_context(
            pan_free_names=True,
            mail_create_nolog=True,
            mail_create_nosubscribe=True,
            tracking_disable=True,
        ).create(
            [
                {
                    "name": attachment.name,
                    "directory_id": folder[:1].id,
                    "attachment_id": attachment.id,
                }
                for attachment in missing
            ]
        )

    @api.model
    def _pan_taken_names(self, parent, wanted):
        """The names under `parent` that a folder named after one of `wanted`
        could clash with: the name itself and its numbered twins. Reading
        every sibling instead made each new record cost the whole folder."""
        stems = {SUFFIX.sub("", name) for name in wanted if name}
        if not stems:
            return []
        clauses = [Domain("name", "in", list(set(wanted) | stems))]
        for stem in stems:
            escaped = stem.replace("\\", "\\\\").replace("%", "\\%")
            escaped = escaped.replace("_", "\\_")
            clauses.append(Domain("name", "=like", f"{escaped}(%"))
        domain = Domain("parent_id", "=", parent.id) & Domain.OR(clauses)
        return self.env["dms.directory"].sudo().search(domain).mapped("name")

    @api.model
    def _pan_record_folders(self, records):
        root = self._pan_root(records._name)
        if not root or not records:
            return self.env["dms.directory"]
        return (
            self.env["dms.directory"]
            .sudo()
            .search(
                [
                    ("storage_id", "=", root.storage_id.id),
                    ("res_model", "=", records._name),
                    ("res_id", "in", records.ids),
                ]
            )
        )

    @api.model
    def _pan_rename_folders(self, records):
        """A renamed company, project or order renames its folder."""
        folders = self._pan_record_folders(records)
        by_id = {record.id: record for record in self._pan_plain(records.sudo())}
        for folder in folders:
            record = by_id.get(folder.res_id)
            new = record and self.env["pan.documents.app"]._pan_label(record)
            if not new or folder.name == new:
                continue
            names = [
                n
                for n in self._pan_taken_names(folder.parent_id, [new])
                if n != folder.name
            ]
            folder.with_context(check_name=False).write(
                {"name": unique_name(new, names)}
            )

    @api.model
    def _pan_merge_folders(self, sources, target):
        """The folders of records that are merged into `target` go into its
        folder, with their files. Without one there, a folder becomes it.

        A folder that is shared, or that gets mail or work of its own, stays as
        it is next to the other: who may see one of the two does not get to see
        what is in the other, and nobody loses what they could open."""
        Directory = self.env["dms.directory"].sudo()
        Attachment = self.env["ir.attachment"].sudo().with_context(dms_file=True)
        of_sources = [("res_model", "=", target._name), ("res_id", "in", sources.ids)]
        folders = Directory.search(of_sources)
        if not folders:
            return
        # First, so a file and its attachment stay of one record.
        Attachment.search(of_sources).write({"res_id": target.id})
        emptied = Directory.browse()
        for folder in folders.filtered(lambda f: f.parent_id not in folders):
            there = Directory.search(
                [
                    ("storage_id", "=", folder.storage_id.id),
                    ("res_model", "=", target._name),
                    ("res_id", "=", target.id),
                ],
                order="parent_path",
                limit=1,
            )
            if not there or folder._pan_stands_alone() or there._pan_stands_alone():
                folder.res_id = target.id
                continue
            folder.message_change_thread(there)
            inside = folder.with_context(active_test=False)
            into = there.with_context(active_test=False)
            names = into.file_ids.mapped("name")
            for dms_file in inside.file_ids:
                name = unique_name(dms_file.name, names, escape_suffix=True)
                names.append(name)
                dms_file.write({"name": name, "directory_id": there.id})
            names = into.child_directory_ids.mapped("name")
            for child in inside.child_directory_ids:
                name = unique_name(child.name, names)
                names.append(name)
                child.write({"name": name, "parent_id": there.id})
            emptied |= folder
        (folders - emptied).write({"res_id": target.id})
        self.env.flush_all()
        emptied.invalidate_recordset()
        emptied.unlink()
        self._pan_rename_folders(target)
