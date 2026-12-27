# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Which apps keep their files in Documents: a line per app, with a switch.

Contacts, Projects, Sales and Work Orders are on from the start, as before there
were lines; dms files their attachments (`RECORD_FOLDERS`). The attachments of the
other apps are filed here, in the same storage: a root folder per app and in it a
folder per record, made with its first file. A file there is the attachment of the
record, and who may read the record may read the file.

Some records have no folder of their own: the files of a product variant are in the
folder of the product, those of a bill in the folder of its journal. Such a file
remembers its record (`pan_of_model`, `pan_of_id`) and follows the access of that.
"""

import json
import logging

from odoo import api, fields, models, tools
from odoo.addons.dms.tools.file import unique_name
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import SQL, ormcache
from odoo.tools.sql import table_exists

from .dms_file import numbered_name
from .pan_documents_setup import BUTTON_ARCH, RECORD_FOLDERS

_logger = logging.getLogger(__name__)

# Set at the install of a new database: apps we know are on by `default` when they
# are first seen. An existing database switches them on itself.
DEFAULTS = "pan_documents.apps_default"
# What the lines were before an uninstall: {model: {...}}
KEPT_APPS = "pan_documents.apps_kept"
BATCH = 200
NOT_FOR = ("ir.", "mail.", "dms.", "discuss.", "bus.", "pan.documents.")
# Models that are written often and never are an app here.
QUIET = ("ir.", "mail.", "dms.", "bus.", "res.users", "pan.documents.")


class PanDocumentsApp(models.Model):
    _name = "pan.documents.app"
    _description = "App with its files in Documents"
    _order = "sequence, id"

    sequence = fields.Integer(default=100)
    name = fields.Char(string="App", compute="_compute_name")
    model_id = fields.Many2one(
        "ir.model",
        string="Folder per",
        required=True,
        ondelete="cascade",
        domain="[('is_mail_thread', '=', True), ('transient', '=', False), "
        "('abstract', '=', False)]",
    )
    model = fields.Char(related="model_id.model", store=True, index=True)
    enabled = fields.Boolean(
        string="Files in Documents",
        help="On: the files of these records are in Documents from now on. "
        "Off: what is there stays, new files are not added.",
    )
    tag_ids = fields.Many2many("dms.tag", string="Tags")
    directory_id = fields.Many2one(
        "dms.directory", string="Folder", readonly=True, ondelete="set null"
    )
    before_id = fields.Integer(readonly=True)
    before_state = fields.Selection(
        [("busy", "In progress"), ("done", "Done")],
        string="Earlier files",
        readonly=True,
    )

    _model_unique = models.Constraint(
        "UNIQUE(model_id)", "This app is in the list already."
    )

    # ------------------------------------------------------------------
    # The apps we know
    # ------------------------------------------------------------------

    @api.model
    def _pan_known(self):
        """{model: how its files are kept}. A bridge adds its own.

        label       the app, in the language of the user
        folder      the name of its folder, in the language of the environment
        names       the fields whose change renames a folder
        named       the field a folder is named after, instead of display_name
        into        {other model: field to the record in whose folder its files go}
        res_fields  {model: binary fields that are documents, not a logo}
        own_groups  who sees a file of the record itself, when the files are of others
        groups      who sees any of it, on top of the access to the record
        form        the form that gets a Documents button; and `into_forms`
        default     on in a new database
        """
        _ = self.env._
        return {
            "res.partner": {"label": _("Contacts"), "sequence": 1},
            "project.project": {"label": _("Projects"), "sequence": 2},
            "sale.order": {"label": _("Sales"), "sequence": 3},
            "fsm.order": {"label": _("Work Orders"), "sequence": 4},
            "product.template": {
                "label": _("Products"),
                "folder": _("Products"),
                "sequence": 20,
                "names": {"name", "default_code"},
                "into": {"product.product": "product_tmpl_id"},
                # No button: the form has one for its own documents.
                "default": True,
            },
            "purchase.order": {
                "label": _("Purchase"),
                "folder": _("Purchase Orders"),
                "sequence": 21,
                "names": {"name"},
                "named": "name",
                "form": "purchase.purchase_order_form",
                "default": True,
            },
            # Off: a receipt also goes to its entry, so in a company that has
            # Accounting on it would be in Documents twice.
            "hr.expense": {
                "label": _("Expenses"),
                "folder": _("Expenses"),
                "sequence": 22,
                "names": {"name"},
                "named": "name",
                "form": "hr_expense.hr_expense_view_form",
            },
            # Off: passports and contracts of people. Whether they are kept in
            # one more place is for the company to decide.
            "hr.employee": {
                "label": _("Employees"),
                "folder": _("Employees"),
                "sequence": 23,
                "names": {"name"},
                "named": "name",
                "groups": "hr.group_hr_user",
                "form": "hr.view_employee_form",
            },
            "hr.applicant": {
                "label": _("Recruitment"),
                "folder": _("Applicants"),
                "sequence": 24,
                "names": {"partner_name"},
                "form": "hr_recruitment.hr_applicant_view_form",
            },
        }

    @api.model
    def _pan_is_new(self):
        """Whether this database began with these apps: then we may choose."""
        return bool(self.env["ir.config_parameter"].sudo().get_param(DEFAULTS))

    @api.model
    def _pan_spec(self, model):
        return self._pan_known().get(model, {})

    @api.depends("model_id")
    @api.depends_context("lang")
    def _compute_name(self):
        for app in self:
            app.name = self._pan_spec(app.model).get("label") or app.model_id.name

    @api.constrains("model_id")
    def _check_model_id(self):
        elsewhere = {
            model
            for spec in self._pan_known().values()
            for model in spec.get("into", ())
        }
        for app in self:
            record = self.env.get(app.model)
            if (
                record is None
                or not app.model_id.is_mail_thread
                or record._abstract
                or record._transient
                or app.model.startswith(NOT_FOR)
                or app.model in elsewhere
            ):
                raise ValidationError(
                    self.env._("Documents has no folders for %s.", app.model_id.name)
                )

    # ------------------------------------------------------------------
    # What is on
    # ------------------------------------------------------------------

    @api.model
    @ormcache()
    def _pan_on(self):
        """Read at every attachment and every write of a record, so cached.

        take    {model of an attachment: (app model, field to its record, fields)}
        names   {model: (fields that rename its folder)}
        moves   {model: field that says in whose folder its files are}
        off     the apps of dms's own road that are switched off
        """
        on = {"take": {}, "names": {}, "moves": {}, "off": frozenset(), "tags": {}}
        if not table_exists(self.env.cr, self._table):
            return on
        off = set()
        known = self._pan_known()
        for app in self.sudo().search([]):
            model, spec = app.model, known.get(app.model, {})
            if app.tag_ids and app.enabled:
                on["tags"][model] = tuple(app.tag_ids.ids)
            if model in RECORD_FOLDERS:
                if not app.enabled:
                    off.add(model)
                continue
            if self.env.get(model) is None:
                continue
            if app.directory_id:
                rec_name = self.env[model]._rec_name
                on["names"][model] = frozenset(spec.get("names") or {rec_name})
            if not app.enabled:
                continue
            of = spec.get("res_fields", {})
            on["take"][model] = (model, None, frozenset(of.get(model, ())))
            for other, field in spec.get("into", {}).items():
                if self.env.get(other) is not None:
                    on["take"][other] = (model, field, frozenset(of.get(other, ())))
                    on["moves"][other] = field
        on["off"] = frozenset(off)
        return on

    @api.model
    def _pan_root(self, model):
        app = self.sudo().search([("model", "=", model)], limit=1)
        return app.directory_id

    @api.model
    def _pan_label(self, record):
        name = self._pan_spec(record._name).get("named")
        return record[name] if name else record.display_name

    # ------------------------------------------------------------------
    # Filing
    # ------------------------------------------------------------------

    @api.model
    def _pan_target(self, model, res_id):
        """(model, id) of the record in whose folder a file of this one belongs."""
        found = self._pan_on()["take"].get(model)
        field = found and found[1]
        if not field:
            field = next(
                (
                    spec["into"][model]
                    for spec in self._pan_known().values()
                    if model in spec.get("into", ())
                ),
                None,
            )
        if not field or self.env.get(model) is None:
            return model, res_id
        record = self.env[model].sudo().browse(res_id).exists()
        return record[field]._name, record[field].id

    @api.model
    def _pan_wants(self, app_model, records):
        """Those of these records whose files are kept. For a switch of its own."""
        return records

    @api.model
    def _pan_tags(self, app_model, record):
        return self._pan_on()["tags"].get(app_model, ())

    def _pan_places(self, attachments):
        """[(attachment, its record, the record of the folder)] of what is kept."""
        take = self._pan_on()["take"]
        by_model = {}
        for one in attachments:
            spec = take.get(one.res_model)
            if (
                spec
                and one.res_id
                and one.type == "binary"
                and (not one.res_field or one.res_field in spec[2])
            ):
                by_model.setdefault(one.res_model, []).append(one)
        places = []
        for model, found in by_model.items():
            app_model, field, _fields = take[model]
            ids = list({one.res_id for one in found})
            records = self.env[model].sudo().browse(ids).exists()
            targets = records[field] if field else records
            wanted = set(self._pan_wants(app_model, targets).ids)
            by_id = {record.id: record for record in records}
            for one in found:
                record = by_id.get(one.res_id)
                target = record and (record[field] if field else record)
                if target and target.id in wanted:
                    places.append((one, record, target))
        return places

    @api.model
    def _pan_file(self, attachments, moved=False, earlier=False):
        """Put these attachments in the folders of their records.

        moved: they were of another record, what is somewhere else goes along.
        earlier: brought in afterwards, so no notes on the records.
        """
        take = self._pan_on()["take"]
        if not moved and not any(
            one.res_id and one.res_model in take for one in attachments
        ):
            return self.env["dms.file"]
        attachments = attachments.sudo()
        places = self._pan_places(attachments)
        File = self.env["dms.file"].sudo().with_context(active_test=False)
        there = File.search(
            [
                ("attachment_id", "in", attachments.ids),
                ("directory_id.storage_id.pan_role", "=", "records"),
                ("directory_id.res_model", "not in", list(RECORD_FOLDERS)),
            ]
        )
        if not places and not there:
            return File
        folders = {}
        for target in {target for _one, _record, target in places}:
            folders.setdefault(target._name, self.env[target._name].sudo())
            folders[target._name] |= target
        by_target = {
            (model, folder.res_id): folder
            for model, targets in folders.items()
            for folder in self._pan_folders(targets)
        }
        have = {one.attachment_id.id: one for one in there}
        kept, vals_list, left = File, [], {}
        for one, record, target in places:
            folder = by_target.get((target._name, target.id))
            if not folder:
                continue  # its app's folder was deleted
            about = target != record
            values = {
                "pan_of_model": record._name if about else False,
                "pan_of_id": record.id if about else False,
            }
            if about:
                values["pan_record_ref"] = f"{record._name},{record.id}"
            now = have.get(one.id)
            if now:
                kept |= now
                self._pan_put(now, folder, values)
                continue
            why = File._pan_not_taken(one.name, one.file_size, one.mimetype)
            if why:
                left.setdefault(record, []).append((one.name, why))
                continue
            who = one.create_uid
            owner = who if not who.share and not who._is_superuser() else None
            vals_list.append(
                {
                    **values,
                    "name": one.name,
                    "directory_id": folder.id,
                    "attachment_id": one.id,
                    "pan_owner_id": owner.id if owner else False,
                    "tag_ids": [(6, 0, self._pan_tags(target._name, target))],
                }
            )
        if not earlier:
            for record, files in left.items():
                File._pan_log_left_out(record, files)
        if moved:
            # Of a record that keeps nothing here: the attachment itself stays.
            (there - kept).with_context(dms_file=True).unlink()
        quiet = File.with_context(
            pan_free_names=True,
            mail_create_nolog=True,
            mail_create_nosubscribe=True,
            tracking_disable=True,
        )
        return kept | quiet.create(vals_list) if vals_list else kept

    @api.model
    def _pan_folders(self, targets):
        Setup = self.env["pan.documents.setup"]
        folders = Setup._pan_record_folders(targets)
        top = folders.filtered(lambda f: f.parent_id.is_root_directory)
        without = targets.filtered(lambda t: t.id not in top.mapped("res_id"))
        if without and Setup._pan_root(targets._name):
            for record in without.sorted("id"):
                Setup._pan_one_at_a_time(record)
            top |= Setup._pan_folders_for(without, force=True)
        return top

    @api.model
    def _pan_put(self, dms_file, folder, values):
        """A file that is here already: in this folder, of this record."""
        now = {name: dms_file[name] or False for name in ("pan_of_model", "pan_of_id")}
        if dms_file.directory_id != folder and not (
            # A folder somebody made in the folder of the same record.
            dms_file.directory_id.res_model == folder.res_model
            and dms_file.directory_id.res_id == folder.res_id
        ):
            taken = set(folder.with_context(active_test=False).file_ids.mapped("name"))
            values = dict(
                values,
                directory_id=folder.id,
                name=numbered_name(dms_file.name, taken),
            )
        elif all(now[name] == values[name] for name in now):
            return
        dms_file.with_context(tracking_disable=True).write(values)

    @api.model
    def _pan_file_again(self, records):
        """The files of these records after they went to another journal."""
        take = self._pan_on()["take"].get(records._name)
        if not take:
            return
        fields_kept = [False, *take[2]]
        attachments = (
            self.env["ir.attachment"]
            .sudo()
            .search(
                [
                    ("res_model", "=", records._name),
                    ("res_id", "in", records.ids),
                    ("res_field", "in", fields_kept),
                ]
            )
        )
        if attachments:
            self._pan_file(attachments, moved=True)

    @api.model
    def _pan_open_files(self, record):
        """The Documents button of a record of these apps."""
        record.ensure_one()
        fields_kept = [False, *self._pan_on()["take"][record._name][2]]
        mine = [("res_model", "=", record._name), ("res_id", "=", record.id)]
        attachments = self.env["ir.attachment"].sudo()
        attachments = attachments.search([*mine, ("res_field", "in", fields_kept)])
        self._pan_file(attachments, earlier=True)
        action = self.env["ir.actions.act_window"]._for_xml_id("dms.action_dms_file")
        action["display_name"] = self.env._("Documents")
        model, res_id = self._pan_target(record._name, record.id)
        if model != record._name:
            # The folder is of the journal: a new file goes on the bill itself.
            action["domain"] = [
                ("pan_of_model", "=", record._name),
                ("pan_of_id", "=", record.id),
            ]
            action["context"] = {"create": False}
            return action
        folder = self._pan_folders(self.env[model].sudo().browse(res_id))
        if not folder:
            raise UserError(
                self.env._("The folder these records had in Documents was deleted.")
            )
        action["domain"] = [("directory_id", "in", folder.ids)]
        action["context"] = {
            "default_directory_id": folder[:1].id,
            "searchpanel_default_directory_id": folder[:1].id,
        }
        return action

    # ------------------------------------------------------------------
    # The switch
    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        apps = super().create(vals_list)
        self.env.registry.clear_cache()
        apps.filtered("enabled")._pan_switched()
        return apps

    def write(self, vals):
        switched = self.browse()
        if "enabled" in vals:
            switched = self.filtered(lambda app: app.enabled != bool(vals["enabled"]))
        if "model_id" in vals and any(a.model_id.id != vals["model_id"] for a in self):
            raise UserError(self.env._("Add another line for another app."))
        res = super().write(vals)
        self.env.registry.clear_cache()
        switched._pan_switched()
        return res

    def unlink(self):
        if not self.env.su and any(self._pan_spec(app.model) for app in self):
            raise UserError(self.env._("Switch this app off instead."))
        self._pan_button(False)
        res = super().unlink()
        self.env.registry.clear_cache()
        return res

    def _pan_switched(self):
        """Do what the switch says. In su: a manager of Documents has no right to
        make a storage follow a model, and that is what the switch is."""
        for app in self.sudo():
            if app.model in RECORD_FOLDERS:
                storage = self._pan_storage()
                kind = 4 if app.enabled else 3
                if (app.model_id in storage.model_ids) != app.enabled:
                    storage.write({"model_ids": [(kind, app.model_id.id)]})
                continue
            if app.enabled and not app.directory_id:
                app._pan_make_root()
            app._pan_button(app.enabled)
        self.env.registry.clear_cache()

    @api.model
    def _pan_storage(self):
        storage = self.env["dms.storage"].sudo()
        return storage.search([("pan_role", "=", "records")], limit=1)

    def _pan_make_root(self):
        self.ensure_one()
        storage = self._pan_storage()
        if not storage:
            raise UserError(
                self.env._("The folder these records had in Documents was deleted.")
            )
        Directory = self.env["dms.directory"].sudo()
        here = [("storage_id", "=", storage.id), ("is_root_directory", "=", True)]
        root = Directory.search([*here, ("res_model", "=", self.model)], limit=1)
        if root:
            root.model_id = self.model_id
        else:
            words = self.env["pan.documents.setup"]._pan_words_of_folders()
            name = (
                self.with_env(words)._pan_spec(self.model).get("folder")
                or self.with_env(words).model_id.name
            )
            name = self.env["pan.documents.setup"]._pan_clean_name(name, self.model)
            root = Directory.create(
                {
                    "name": unique_name(
                        name, storage.root_directory_ids.mapped("name")
                    ),
                    "is_root_directory": True,
                    "storage_id": storage.id,
                    "model_id": self.model_id.id,
                    "res_model": self.model,
                }
            )
        self.directory_id = root

    def _pan_button(self, shown):
        """The Documents button on the forms of this app."""
        View = self.env["ir.ui.view"].sudo()
        for app in self:
            for model, form in app._pan_forms().items():
                xml_id = f"pan_documents.button_{model.replace('.', '_')}"
                view = self.env.ref(xml_id, raise_if_not_found=False)
                if view:
                    view.sudo().active = shown
                    continue
                if not shown or not form:
                    continue
                try:
                    with (
                        self.env.cr.savepoint(),
                        tools.mute_logger("odoo.addons.base.models.ir_ui_view"),
                    ):
                        view = View.create(
                            {
                                "name": f"{model}.form.pan_documents",
                                "model": model,
                                "inherit_id": form.id,
                                "arch_db": BUTTON_ARCH,
                                "priority": 90,
                            }
                        )
                except (ValidationError, ValueError):
                    _logger.info("Documents Pro: no place for a button on %s", model)
                    continue
                self.env["ir.model.data"].sudo()._update_xmlids(
                    [{"xml_id": xml_id, "record": view, "noupdate": True}]
                )
                self.env.ref("base.module_pan_documents").sudo()._update_translations()

    def _pan_forms(self):
        """{model: the form that gets a button}"""
        self.ensure_one()
        View = self.env["ir.ui.view"].sudo()
        spec = self._pan_spec(self.model)
        if spec:
            forms = {self.model: spec.get("form"), **spec.get("into_forms", {})}
            return {
                model: self.env.ref(form, raise_if_not_found=False)
                for model, form in forms.items()
                if form
            }
        # Of another app the form everybody gets, when it has a place for buttons.
        form = View.browse(View.default_view(self.model, "form") or [])
        while form and form.mode != "primary":
            form = form.inherit_id
        return {self.model: form}

    # ------------------------------------------------------------------
    # The files of before
    # ------------------------------------------------------------------

    def action_pan_bring_earlier(self):
        """A first batch now, the rest in the background."""
        self.ensure_one()
        self.check_access("write")
        if not self.enabled:
            raise UserError(self.env._("Switch this app on first."))
        app = self.sudo()
        if app.before_state != "busy":
            app.write({"before_state": "busy", "before_id": 0})
        if app._pan_bring_batch():
            self.env.ref("pan_documents.cron_bring_earlier").sudo()._trigger()
        return True

    def _pan_earlier_domain(self):
        self.ensure_one()
        if self.model in RECORD_FOLDERS:
            models_and_fields = {self.model: ()}
        else:
            models_and_fields = {
                model: found[2]
                for model, found in self._pan_on()["take"].items()
                if found[0] == self.model
            }
        return Domain.OR(
            Domain("res_model", "=", model)
            & Domain("res_id", "!=", 0)
            & Domain("res_field", "in", [False, *kept])
            for model, kept in models_and_fields.items()
        )

    def _pan_bring_batch(self, limit=BATCH):
        """The newest files that were not looked at yet. How many are left."""
        self.ensure_one()
        Attachment = self.env["ir.attachment"].sudo()
        domain = self._pan_earlier_domain()
        if self.before_id:
            domain &= Domain("id", "<", self.before_id)
        batch = Attachment.search(domain, order="id desc", limit=limit)
        if batch:
            self._pan_bring(batch)
            self.before_id = min(batch.ids)
            domain &= Domain("id", "<", self.before_id)
        left = Attachment.search_count(domain) if len(batch) == limit else 0
        if not left:
            self.write({"before_state": "done", "before_id": 0})
        return left

    def _pan_bring(self, attachments):
        if self.model not in RECORD_FOLDERS:
            self._pan_file(attachments, earlier=True)
            return
        Setup = self.env["pan.documents.setup"]
        for res_id, ones in attachments.grouped("res_id").items():
            record = self.env[self.model].sudo().browse(res_id).exists()
            if record and ones:
                folder = Setup._pan_folders_for(record, force=True)
                Setup._pan_file_attachments(record, folder)

    @api.model
    def _pan_cron_bring_earlier(self):
        busy = self.sudo().search([("before_state", "=", "busy")])
        busy.filtered(lambda app: not app.enabled).before_state = False
        Cron = self.env["ir.cron"]
        for app in busy.filtered("enabled"):
            left = True
            while left:
                left = app._pan_bring_batch()
                if not Cron._commit_progress(1, remaining=left // BATCH + bool(left)):
                    return

    # ------------------------------------------------------------------
    # Setup: a line per app that is installed
    # ------------------------------------------------------------------

    @api.model
    def _pan_ensure_apps(self):
        Setup = self.env["pan.documents.setup"]
        known = self._pan_known()
        made = Setup._pan_made()
        gone = {
            key
            for key in made
            if key.startswith("app:") and self.env.get(key[4:]) is None
        }
        if gone:
            Setup._pan_set_made(made - gone)
        Setup._pan_drop_empty_folders()
        params = self.env["ir.config_parameter"].sudo()
        kept = json.loads(params.get_param(KEPT_APPS) or "{}")
        for model in [*known, *(m for m in kept if m not in known)]:
            if self.env.get(model) is None or not Setup._pan_once(f"app:{model}"):
                continue
            if self.search_count([("model", "=", model)]):
                continue
            spec, before = known.get(model, {}), kept.pop(model, None) or {}
            default = bool(spec.get("default") and self._pan_is_new())
            enabled = before.get("enabled", default or model in RECORD_FOLDERS)
            if enabled and model not in RECORD_FOLDERS and not self._pan_storage():
                enabled = False
            tags = self.env["dms.tag"].browse(before.get("tags", [])).exists()
            app = self.create(
                {
                    "model_id": self.env["ir.model"]._get_id(model),
                    "sequence": spec.get("sequence", 100),
                    "tag_ids": [(6, 0, tags.ids)],
                    "directory_id": self.env["dms.directory"]
                    .browse(before.get("folder") or [])
                    .exists()
                    .id,
                }
            )
            if model in RECORD_FOLDERS:
                app.directory_id = Setup._pan_root(model)
                super(PanDocumentsApp, app).write({"enabled": enabled})
                if not enabled:
                    app._pan_switched()
            elif enabled:
                app.enabled = True
        if params.get_param(KEPT_APPS):
            params.set_param(KEPT_APPS, json.dumps(kept) if kept else False)
        self.env.registry.clear_cache()

    @api.model
    def _pan_keep_apps(self):
        """What an uninstall takes away, for the install after that."""
        return {
            app.model: {
                "enabled": app.enabled,
                "tags": app.tag_ids.ids,
                "folder": app.directory_id.id,
            }
            for app in self.sudo().search([])
        }

    @api.model
    def _pan_find_records(self):
        """Files in the folder of one record that are the attachment of another:
        after an uninstall and an install they do not say so any more, and would
        open for who can read the first."""
        self.env.flush_all()
        self.env.cr.execute(
            SQL(
                """
                UPDATE dms_file f SET pan_of_model = a.res_model, pan_of_id = a.res_id
                FROM dms_directory d, dms_storage s, ir_attachment a
                WHERE d.id = f.directory_id AND s.id = d.storage_id
                  AND s.pan_role = 'records' AND a.id = f.attachment_id
                  AND f.pan_of_model IS NULL AND a.res_id != 0
                  AND a.res_model IS NOT NULL
                  AND (a.res_model, a.res_id) != (d.res_model, d.res_id)
                  AND d.res_model != ALL(%s)
                """,
                list(RECORD_FOLDERS),
            )
        )
        self.env["dms.file"].invalidate_model(["pan_of_model", "pan_of_id"])
