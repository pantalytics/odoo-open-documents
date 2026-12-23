# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Which fields someone fills in, on the models of dms.

A list of what is allowed: a field that is not on it, also one that a later
version of dms adds, is for a manager of Documents. A field the customer made
is for everyone; a module that adds one adds it to `_pan_user_fields`. What follows from the
folder or the content is for nobody. Superuser is not asked: dms and a
migration know what they do. A value that is there already, or that a new
record gets anyway, is no change.
"""

from odoo import Command, api, models
from odoo.exceptions import AccessError

X2MANY = ("one2many", "many2many")
# Said by `_pan_check_values`, which also knows what they are for.
DEFAULTS_CHECKED = {"group_ids", "inherit_group_ids"}


def ids_after(commands, ids=()):
    """The ids these x2many commands leave, or None when they make or change
    records themselves."""
    ids = set(ids)
    for command in commands or []:
        kind, *rest = (
            command if isinstance(command, (list, tuple)) else (Command.LINK, command)
        )
        if kind == Command.LINK:
            ids.add(rest[0])
        elif kind == Command.UNLINK:
            ids.discard(rest[0])
        elif kind in (Command.CLEAR, Command.SET):
            ids = set(rest[1]) if kind == Command.SET else set()
        else:
            return None
    return ids


class PanDocumentsFields(models.AbstractModel):
    _name = "pan.documents.fields"
    _description = "Documents Pro: who fills in what"

    # What everyone who may change the record fills in.
    _pan_user_fields = frozenset()
    # Follow from the folder or the content, though not computed.
    _pan_follow_fields = frozenset({"complete_name", "parent_path"})

    @api.model
    def _pan_decides_access(self):
        """Whether the user may say who opens what: a manager of Documents."""
        return self.env.su or self.env.user.has_group("dms.group_dms_manager")

    @api.model
    def _pan_follows(self, name):
        """Whether nobody fills this in: it follows from the folder or the
        content. A link is made by sharing."""
        field = self._fields.get(name)
        return name in self._pan_follow_fields or bool(
            field
            and field.store
            and field.readonly
            and (field.related or field.compute)
        )

    @api.model
    def _pan_for_managers(self, name):
        """Whether only a manager fills this in. A field that keeps nothing is
        for nobody in particular."""
        field = self._fields.get(name)
        return bool(
            field
            and (field.store or field.inverse)
            and not field.manual  # one the customer made
            and name not in self._pan_user_fields
            and name != "access_token"
        )

    @api.model
    def _pan_plain_default(self, name):
        """What a new record gets when nobody says anything, without the
        defaults of the user or of the screen."""
        Model, field = self, self._fields[name]
        while field.inherited or (field.related and not field.default):
            field = field.related_field
            Model = self.env[field.model_name]
        value = field.default(Model) if field.default else False
        return (
            field.convert_to_write(
                field.convert_to_record(
                    field.convert_to_cache(value, Model, validate=False), Model
                ),
                Model,
            )
            if value
            else False
        )

    def _pan_same(self, name, value, now):
        if self._fields[name].type in X2MANY:
            return ids_after(value, ids_after(now)) == ids_after(now)
        return (value or False) == (now or False)

    @api.model
    def _pan_refuse(self, names):
        follows = {name for name in names if self._pan_follows(name)}
        if "access_token" in names:
            raise AccessError(self.env._("A link is made with Share, not typed."))
        if follows:
            raise AccessError(
                self.env._(
                    "These follow from the folder or the content: %s. Leave them out.",
                    ", ".join(sorted(follows)),
                )
            )
        if names:
            raise AccessError(
                self.env._(
                    "Only a manager of Documents can fill in: %s.",
                    ", ".join(sorted(names)),
                )
            )

    @api.model
    def _pan_check_new(self, vals_list):
        """What is filled in for new ones."""
        if self.env.su:
            return
        manager = self._pan_decides_access()
        refused = set()
        for vals in vals_list:
            for name, value in vals.items():
                if name == "access_token":
                    wrong = bool(value)
                elif self._pan_follows(name):
                    wrong = True
                elif manager or not self._pan_for_managers(name):
                    continue
                elif name == "storage_id" and vals.get("parent_id"):
                    continue  # dms takes the one of the folder it is in
                else:
                    now = self._pan_plain_default(name)
                    wrong = not self._pan_same(name, value, now)
                if wrong:
                    refused.add(name)
        self._pan_refuse(refused)

    def _pan_check_changed(self, vals):
        """What is filled in for these."""
        if self.env.su:
            return
        manager = self._pan_decides_access()
        refused = set()
        for name, value in vals.items():
            if name == "access_token":
                if value:
                    refused.add(name)
            elif self._pan_follows(name) or (
                not manager and self._pan_for_managers(name)
            ):
                field = self._fields[name]
                for one in self.sudo():
                    now = field.convert_to_write(one[name], one)
                    if not self._pan_same(name, value, now):
                        refused.add(name)
        self._pan_refuse(refused)

    @api.model
    def default_get(self, fields):
        """Defaults, also those everyone can set for themselves, only for what
        one fills in."""
        res = super().default_get(fields)
        user = self.env.user
        manager = user._is_superuser() or user.has_group("dms.group_dms_manager")
        for name in list(res):
            if name == "access_token" or self._pan_follows(name):
                del res[name]
            elif (
                not manager
                and name not in DEFAULTS_CHECKED
                and self._pan_for_managers(name)
            ):
                res[name] = self._pan_plain_default(name)
        return res


class DmsCategory(models.Model):
    _name = "dms.category"
    _inherit = ["dms.category", "pan.documents.fields"]

    _pan_user_fields = frozenset(
        {"name", "active", "code", "parent_id", "child_category_ids", "tag_ids"}
    )

    @api.model_create_multi
    def create(self, vals_list):
        self._pan_check_new(vals_list)
        return super().create(vals_list)

    def write(self, vals):
        self._pan_check_changed(vals)
        return super().write(vals)


class DmsTag(models.Model):
    _name = "dms.tag"
    _inherit = ["dms.tag", "pan.documents.fields"]

    _pan_user_fields = frozenset({"name", "active", "category_id", "color"})

    @api.model_create_multi
    def create(self, vals_list):
        self._pan_check_new(vals_list)
        return super().create(vals_list)

    def write(self, vals):
        self._pan_check_changed(vals)
        return super().write(vals)
