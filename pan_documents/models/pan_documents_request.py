# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Ask somebody for a file.

The place of the file is in its folder from the start. The person who is asked
gets a mail with a link that takes this one file and opens nothing else; they
need no login. The link is of this request alone and ends with it.
"""

import base64
import os
import uuid
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain
from odoo.tools import consteq, email_normalize, format_date

from .dms_file import numbered_name
from .languages import office
from .pan_documents_setup import RECORD_FOLDERS

LINK_DAYS = "pan_documents.request_days"
DAYS_AFTER_DUE, DAYS_WITHOUT_DUE = 30, 90
# What the requester fills in, and what of it can still change once it is sent.
FILLED_IN = {
    "name",
    "partner_id",
    "due_date",
    "directory_id",
    "tag_ids",
    "message",
    "reminder_days",
    "res_model",
    "res_id",
}
AFTER_SENDING = {"due_date", "message", "reminder_days"}


class PanDocumentsRequest(models.Model):
    _name = "pan.documents.request"
    _description = "Document Request"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "due_date, id desc"

    name = fields.Char(string="Document", required=True)
    partner_id = fields.Many2one(
        "res.partner", string="Ask", required=True, index=True, tracking=True
    )
    user_id = fields.Many2one(
        "res.users",
        string="Requested by",
        required=True,
        readonly=True,
        index=True,
        default=lambda self: self.env.user,
    )
    due_date = fields.Date(tracking=True)
    directory_id = fields.Many2one(
        "dms.directory", string="Folder", ondelete="set null", index=True
    )
    tag_ids = fields.Many2many("dms.tag", string="Tags")
    message = fields.Text()
    reminder_days = fields.Integer(
        string="Reminder",
        help="Days before the due date. 0: no reminder by itself.",
    )
    res_model = fields.Char(string="Record Model", index=True)
    res_id = fields.Many2oneReference(string="Record ID", model_field="res_model")
    record_ref = fields.Reference(
        selection="_selection_record_ref",
        string="For",
        compute="_compute_record_ref",
    )
    file_id = fields.Many2one(
        "dms.file", string="File", readonly=True, ondelete="set null", index=True
    )
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("open", "Open"),
            ("received", "Received"),
            ("cancelled", "Cancelled"),
        ],
        string="Status",
        required=True,
        readonly=True,
        default="draft",
        index=True,
        tracking=True,
    )
    sent_date = fields.Date(readonly=True, copy=False)
    received_date = fields.Datetime(string="Received on", readonly=True, copy=False)
    reminded_date = fields.Date(string="Last Reminder", readonly=True, copy=False)
    link_until = fields.Date(string="Link ends on", compute="_compute_link_until")
    is_late = fields.Boolean(
        string="Late", compute="_compute_is_late", search="_search_is_late"
    )
    access_token = fields.Char(copy=False, groups=fields.NO_ACCESS)

    @api.model
    def _pan_record_models(self):
        """The models whose records keep their files in a folder of their own.
        Not those whose files are in the folder of another: a bill, a variant."""
        on = self.env["pan.documents.app"]._pan_on()
        own = {model for model in RECORD_FOLDERS if model in self.env}
        own |= {model for model, (_app, field, _f) in on["take"].items() if not field}
        return own - on["off"]

    @api.model
    def _selection_record_ref(self):
        models_ = self.env["ir.model"].sudo()
        models_ = models_.search([("model", "in", list(self._pan_record_models()))])
        return [(model.model, model.name) for model in models_]

    @api.depends("res_model", "res_id")
    @api.depends_context("uid")
    def _compute_record_ref(self):
        """Empty for a record the user cannot open: Odoo gives the name of some,
        an employee, to everyone."""
        self.record_ref = False
        models_ = self._pan_record_models()
        about = self.filtered(lambda one: one.res_model in models_ and one.res_id)
        for model, requests in about.grouped("res_model").items():
            records = self.env[model].sudo(False).browse(set(requests.mapped("res_id")))
            opened = set(records.exists()._filtered_access("read").ids)
            for one in requests.filtered(lambda one: one.res_id in opened):
                one.record_ref = f"{model},{one.res_id}"

    @api.depends("due_date", "sent_date")
    def _compute_link_until(self):
        try:
            param = self.env["ir.config_parameter"].sudo().get_param(LINK_DAYS)
            days = int(param or DAYS_AFTER_DUE)
        except ValueError:
            days = DAYS_AFTER_DUE
        for one in self:
            sent = one.sent_date or fields.Date.context_today(one)
            until = sent + timedelta(days=DAYS_WITHOUT_DUE)
            if one.due_date:
                until = max(one.due_date, sent) + timedelta(days=days)
            one.link_until = until

    @api.depends("due_date", "state")
    def _compute_is_late(self):
        today = fields.Date.context_today(self)
        for one in self:
            one.is_late = bool(
                one.state == "open" and one.due_date and one.due_date < today
            )

    @api.model
    def _search_is_late(self, operator, value):
        if operator != "in":
            return NotImplemented
        today = fields.Date.context_today(self)
        return Domain("state", "=", "open") & Domain("due_date", "<", today)

    # -- who fills in what -------------------------------------------------

    @api.model
    def _pan_plain_fields(self):
        """Of mail, and what the customer made."""
        thread = set(self.env["mail.thread"]._fields)
        thread |= set(self.env["mail.activity.mixin"]._fields)
        manual = {name for name, field in self._fields.items() if field.manual}
        return thread | manual

    def _pan_check_place(self):
        """Where the file goes: a folder one can open, or the one of a record one
        may change."""
        models_ = self._pan_record_models()
        for one in self:
            if one.res_model or one.res_id:
                if one.res_model not in models_ or not one.res_id:
                    raise UserError(
                        self.env._("Documents has no folder for this record.")
                    )
                record = self.env[one.res_model].browse(one.res_id).exists()
                if not record:
                    raise UserError(self.env._("This record was deleted."))
                record.check_access("write")
            elif one.directory_id:
                one.directory_id.check_access("read")

    @api.model_create_multi
    def create(self, vals_list):
        if self.env.su:
            return super().create(vals_list)
        allowed = FILLED_IN | self._pan_plain_fields()
        out = []
        for vals in vals_list:
            typed = {
                name: value
                for name, value in vals.items()
                if name in allowed
                or (name == "user_id" and value == self.env.uid)
                or (name == "state" and value == "draft")
            }
            if set(vals) - set(typed):
                self._pan_refuse(set(vals) - set(typed))
            # A default everyone can set for themselves says nothing here.
            out.append(
                dict(
                    typed,
                    user_id=self.env.uid,
                    state="draft",
                    file_id=False,
                    sent_date=False,
                    received_date=False,
                    reminded_date=False,
                )
            )
        requests = super().create(out)
        requests._pan_check_place()
        return requests

    def write(self, vals):
        if self.env.su:
            return super().write(vals)
        sent = self.filtered(lambda one: one.state != "draft")
        allowed = self._pan_plain_fields() | (AFTER_SENDING if sent else FILLED_IN)
        if set(vals) - allowed:
            self._pan_refuse(set(vals) - allowed)
        res = super().write(vals)
        if {"directory_id", "res_model", "res_id"} & set(vals):
            self._pan_check_place()
        return res

    @api.model
    def _pan_refuse(self, names):
        raise AccessError(
            self.env._("This cannot be changed by hand: %s.", ", ".join(sorted(names)))
        )

    @api.ondelete(at_uninstall=False)
    def _unlink_except_open(self):
        if any(one.state == "open" for one in self):
            raise UserError(self.env._("Cancel the request before you delete it."))

    # -- the life of a request ---------------------------------------------

    def _pan_folder(self):
        """The folder the file goes in now."""
        one = self.sudo()
        if not one.res_model:
            return one.directory_id
        if one.res_model not in self.env:
            return self.env["dms.directory"].sudo()
        record = self.env[one.res_model].sudo().browse(one.res_id).exists()
        if not record:
            return self.env["dms.directory"].sudo()
        if one.res_model not in RECORD_FOLDERS:
            return self.env["pan.documents.app"].sudo()._pan_folders(record)[:1]
        Setup = self.env["pan.documents.setup"]
        return Setup._pan_folders_for(record, force=True)[:1]

    def _pan_make_place(self):
        """The file that is still to come, made as the requester: they need the
        right to add files there."""
        self.ensure_one()
        folder = self._pan_folder()
        if not folder:
            raise UserError(self.env._("Choose a folder."))
        File = self.env["dms.file"].with_context(pan_free_names=True)
        return File.create(
            {
                "name": self.name,
                "directory_id": folder.id,
                "attachment_id": False,
                "tag_ids": [fields.Command.set(self.tag_ids.ids)],
                "pan_partner_id": self.partner_id.id,
            }
        )

    def _pan_check_mine(self):
        self.check_access("write")

    def action_send(self):
        """Ask. Also again, after it was received or cancelled: with a new link."""
        for one in self:
            one._pan_check_mine()
            one._pan_lock()
            if one.state == "open":
                raise UserError(self.env._("%s is asked for already.", one.name))
            if not email_normalize(one.partner_id.email or ""):
                raise UserError(
                    self.env._("%s has no email address.", one.partner_id.display_name)
                )
            one._pan_check_place()
            place = one._pan_make_place()
            one.sudo().write(
                {
                    "state": "open",
                    "file_id": place.id,
                    "directory_id": place.sudo().directory_id.id,
                    "access_token": str(uuid.uuid4()),
                    "sent_date": fields.Date.context_today(one),
                    "received_date": False,
                    "reminded_date": False,
                }
            )
            one.sudo().activity_schedule(
                "mail.mail_activity_data_todo",
                date_deadline=one.due_date or one.link_until,
                summary=one.name,
                user_id=one.user_id.id,
            )
            one._pan_mail("pan_documents.mail_template_request")

    def action_remind(self):
        for one in self:
            one._pan_check_mine()
            one._pan_remind()

    def _pan_remind(self):
        self.ensure_one()
        if not self._pan_link_runs():
            raise UserError(
                self.env._("The link of %s ended. Choose a later due date.", self.name)
            )
        self.sudo().reminded_date = fields.Date.context_today(self)
        self._pan_mail("pan_documents.mail_template_request_reminder")

    def action_cancel(self):
        for one in self:
            one._pan_check_mine()
            one._pan_lock()
            if one.state != "open":
                raise UserError(self.env._("%s is not open.", one.name))
            one._pan_close("cancelled")

    def _pan_close(self, state):
        """The link ends. A place nothing came in goes."""
        one = self.sudo()
        place = one.file_id
        one.write({"state": state, "access_token": False})
        one.activity_ids.filtered("automated").unlink()
        if state == "cancelled" and place and not place._pan_has_content():
            place.unlink()

    def _pan_lock(self):
        """Two at once, two uploads or an upload and a cancel, wait here."""
        self.ensure_one()
        self.flush_recordset()
        self.env.cr.execute(
            "SELECT id FROM pan_documents_request WHERE id = %s FOR UPDATE", [self.id]
        )
        self.invalidate_recordset()

    # -- the link ----------------------------------------------------------

    def _pan_link_runs(self):
        self.ensure_one()
        one = self.sudo()
        today = fields.Date.context_today(one.with_context(tz=one.user_id.tz))
        return bool(
            one.state == "open"
            and one.access_token
            and one.link_until >= today
            and (one.res_model or one.directory_id)
            and one._pan_folder()
        )

    @api.model
    def _pan_of_link(self, request_id, token):
        """The request this is the personal link of, or none. It can be one that
        ended meanwhile: see `_pan_link_runs`."""
        one = self.sudo().browse(request_id).exists()
        if one and one.access_token and token and consteq(one.access_token, token):
            return one
        return self.sudo().browse()

    def _pan_url(self):
        one = self.sudo()
        return f"{one.get_base_url()}/documents/request/{one.id}/{one.access_token}"

    def _pan_receive(self, filename, content):
        """The file came in, by the link. Gives why not, or None."""
        self._pan_lock()
        one = self.sudo()
        if not one._pan_link_runs():
            return self.env._("This link has ended.")
        File = self.env["dms.file"].sudo()
        extension = os.path.splitext(filename or "")[1][:20]
        name = one.name
        if extension and not name.lower().endswith(extension.lower()):
            name += extension
        why = File._pan_not_taken(name, len(content), content=content)
        if why or not content:
            return why or self.env._("Choose a file.")
        place = one.file_id
        # Where it is by now, or where it belongs when the place is gone.
        folder = place.directory_id if place.active else one._pan_folder()
        values = {
            "name": name,
            "content": base64.b64encode(content),
            "pan_by_link": True,
        }
        # In the folder of a record a file is an attachment of that record, made
        # together with it.
        of_record = folder.storage_id.save_type == "attachment"
        if place.active and (place._pan_has_content() or place.locked_by):
            place = File  # a colleague put something there, or holds it
        if not place.active or of_record:
            if place and not place._pan_has_content():
                place.unlink()
            place = File.with_context(pan_free_names=True).create(
                {
                    **values,
                    "directory_id": folder.id,
                    "tag_ids": [fields.Command.set(one.tag_ids.ids)],
                    "pan_partner_id": one.partner_id.id,
                    "pan_owner_id": one.user_id.id,
                    "pan_company_id": folder.pan_company_id.id
                    or one.user_id.company_id.id,
                }
            )
        else:
            values["name"] = place._pan_free_name(name)
            place.with_context(pan_request_receives=True).write(values)
        one._pan_received(place)
        return None

    def _pan_received(self, dms_file):
        """Done: the activity closes and the requester hears it."""
        for one in self.sudo():
            words = one.with_context(lang=one.user_id.lang).env
            body = words._("%(file)s came in.", file=dms_file.name)
            one.activity_ids.filtered("automated").action_feedback(feedback=body)
            one.write(
                {
                    "state": "received",
                    "received_date": fields.Datetime.now(),
                    "file_id": dms_file.id,
                    "access_token": False,
                }
            )
            one.message_notify(
                partner_ids=one.user_id.partner_id.ids,
                subject=words._("Received: %s", one.name),
                body=body,
                author_id=one.partner_id.id,
                email_from=one.partner_id.email_formatted,
            )

    # -- mail --------------------------------------------------------------

    def _pan_mail(self, template):
        """To who is asked, in their language. The mail is of no record: the link
        in it is for them alone, not for who reads the chatter."""
        self.ensure_one()
        one, sender = self.sudo(), self.sudo().user_id
        self.env.ref(template).sudo().with_context(pan_link=one._pan_url()).send_mail(
            one.id,
            email_values={
                "email_from": sender.email_formatted or one.env.company.email_formatted,
                "reply_to": sender.email_formatted,
                "author_id": sender.partner_id.id,
                "model": False,
                "res_id": False,
            },
        )
        text = office(self.env)._("Email sent to %s", one.partner_id.display_name)
        one._message_log(body=text)

    @api.model
    def _cron_remind(self):
        """Requests that say how many days before the due date. Once each."""
        waiting = self.sudo().search(
            [
                ("state", "=", "open"),
                ("reminder_days", ">", 0),
                ("due_date", "!=", False),
                ("reminded_date", "=", False),
            ]
        )
        for one in waiting:
            today = fields.Date.context_today(one.with_context(tz=one.user_id.tz))
            first = one.due_date - timedelta(days=one.reminder_days)
            # Not on the day it was asked: that mail was the first.
            if first <= today <= one.due_date and one.sent_date < today:
                if one._pan_link_runs() and email_normalize(one.partner_id.email or ""):
                    one._pan_remind()

    def _pan_due_text(self):
        """The due date for a page or a mail, in the language of its reader."""
        return format_date(self.env, self.due_date) if self.due_date else ""


class DmsFile(models.Model):
    _inherit = "dms.file"

    pan_request_ids = fields.One2many(
        "pan.documents.request", "file_id", string="Requests", readonly=True
    )
    pan_requested = fields.Boolean(
        string="Requested",
        compute="_compute_pan_requested",
        search="_search_pan_requested",
        compute_sudo=True,
        help="Somebody was asked for this file and it did not come yet.",
    )

    @api.depends("pan_request_ids.state")
    def _compute_pan_requested(self):
        for one in self:
            one.pan_requested = "open" in one.pan_request_ids.mapped("state")

    @api.model
    def _search_pan_requested(self, operator, value):
        if operator != "in":
            return NotImplemented
        Request = self.env["pan.documents.request"].sudo()
        return Domain("id", "in", Request.search([("state", "=", "open")]).file_id.ids)

    def _pan_has_content(self):
        self.ensure_one()
        one = self.sudo().with_context(bin_size=False)
        return bool(one.content or one.pan_url)

    def _pan_free_name(self, name):
        """`name`, or with a number when another file has it."""
        folder = self.sudo().directory_id
        others = folder.file_ids - self.sudo()
        clean = self.env["pan.documents.setup"]._pan_clean_name(name, "file")
        return numbered_name(clean, set(others.mapped("name")))

    def write(self, vals):
        """A colleague who puts the file in its place answers the request."""
        res = super().write(vals)
        if (vals.get("content") or vals.get("pan_url")) and not self.env.context.get(
            "pan_request_receives"
        ):
            Request = self.env["pan.documents.request"].sudo()
            for request in Request.search(
                [("file_id", "in", self.ids), ("state", "=", "open")]
            ):
                request._pan_received(request.file_id)
        return res


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    def session_info(self):
        info = super().session_info()
        if self.env.user.has_group("dms.group_dms_user"):
            models_ = self.env["pan.documents.request"]._pan_record_models()
            info["pan_documents_request_models"] = sorted(
                model for model in models_ if self.env[model].has_access("write")
            )
        return info


class IrActionsActions(models.Model):
    _inherit = "ir.actions.actions"

    def get_bindings(self, model_name):
        """Request Document in the Action menu of what has a folder, for who can
        put files there. In a folder the form knows: see `request.esm.js`."""
        result = super().get_bindings(model_name)
        models_ = self.env["pan.documents.request"]._pan_record_models()
        if model_name == "dms.directory":
            action = self.env.ref(
                "pan_documents.action_request_in_folder", raise_if_not_found=False
            )
            for values in result.get("action", []):
                if action and values["id"] == action.id:
                    values["pan_needs"] = "pan_may_add"
        if (
            model_name in models_
            and self.env.user.has_group("dms.group_dms_user")
            and self.env[model_name].has_access("write")
        ):
            action = self.env.ref(
                "pan_documents.action_request_for_record", raise_if_not_found=False
            )
            if action:
                values = action.sudo().read(["name", "binding_view_types"])[0]
                result["action"] = [*result.get("action", []), values]
        return result
