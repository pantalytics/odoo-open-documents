# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""What dms says from its Python code. Odoo looks for the Dutch of such a text in the
module that says it, and dms has none: here it is ours."""

from contextlib import contextmanager

from odoo import api, models
from odoo.exceptions import UserError


def words(env):
    _ = env._
    return [
        _("A directory can't be a root and have a parent directory."),
        _("A directory has to have a parent directory."),
        _("A directory has to have model in attachment storage."),
        _("A file must have model and resource ID in attachment storage."),
        _("A root directory has to have a storage."),
        _("Error! You cannot create recursive categories."),
        _("Error! You cannot create recursive directories."),
        _("It is not possible to change the storage."),
        _("It is not possible to change to a parent with other storage."),
        _("Only files in the same root directory can be moved."),
        _("Only managers can execute this action."),
        _("Something horrible happened"),
        _("The file has a forbidden file extension."),
        _(
            "The maximum upload size is %s MB.",
            env["dms.file"]._get_binary_max_size(),
        ),
        _("This directory needs to be associated to a record."),
        _("You are not allowed to upload a file here."),
    ]


def in_own_words(env, text):
    english = words(env(context={**env.context, "lang": "en_US"}))
    return dict(zip(english, words(env), strict=True)).get(text, text)


@contextmanager
def errors_in_own_words(env):
    try:
        yield
    except UserError as error:
        text = in_own_words(env, str(error))
        if text == str(error):
            raise
        raise type(error)(text) from error


class DmsSecurityMixin(models.AbstractModel):
    _inherit = "dms.security.mixin"

    def _validate_fields(self, field_names, excluded_names=()):
        with errors_in_own_words(self.env):
            return super()._validate_fields(field_names, excluded_names)


class DmsDirectory(models.Model):
    _inherit = "dms.directory"

    @api.depends_context("lang")
    def _compute_count_directories(self):
        res = super()._compute_count_directories()
        for folder in self:
            folder.count_directories_title = self.env._(
                "%s Subdirectories", folder.count_directories
            )
        return res

    @api.depends_context("lang")
    def _compute_count_files(self):
        res = super()._compute_count_files()
        for folder in self:
            folder.count_files_title = self.env._("%s Files", folder.count_files)
        return res

    def copy_data(self, default=None):
        vals_list = super().copy_data(default)
        for folder, vals in zip(self, vals_list, strict=True):
            if folder.code and vals.get("code") == f"{folder.code} (Copy)":
                vals["code"] = self.env._("%s (copy)", folder.code)
        return vals_list

    def write(self, vals):
        with errors_in_own_words(self.env):
            return super().write(vals)


class DmsFile(models.Model):
    _inherit = "dms.file"

    def action_wizard_dms_file_move(self):
        with errors_in_own_words(self.env):
            return super().action_wizard_dms_file_move()


class DmsStorage(models.Model):
    _inherit = "dms.storage"

    def action_storage_migrate(self):
        with errors_in_own_words(self.env):
            return super().action_storage_migrate()


class DmsCategory(models.Model):
    _inherit = "dms.category"

    def _validate_fields(self, field_names, excluded_names=()):
        with errors_in_own_words(self.env):
            return super()._validate_fields(field_names, excluded_names)

    def copy_data(self, default=None):
        vals_list = super().copy_data(default)
        for category, vals in zip(self, vals_list, strict=True):
            for name in ("name", "code"):
                if category[name] and vals.get(name) == f"{category[name]} (Copy)":
                    vals[name] = self.env._("%s (copy)", category[name])
        return vals_list


class DmsAccessGroup(models.Model):
    _inherit = "dms.access.group"

    def copy_data(self, default=None):
        vals_list = super().copy_data(default)
        for group, vals in zip(self, vals_list, strict=True):
            vals["name"] = self.env._("%s (copy)", group.name)
        return vals_list
