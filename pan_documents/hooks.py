# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Install and uninstall.

Storages, folders, files and access groups belong to dms and stay after an
uninstall. The rules this module adds do not, so before it goes it closes, with
what dms has itself, everything those rules kept closed. What was whose is kept
in the setting `pan_documents.kept`, and an install after that picks it up.
"""

import json
import logging

from odoo.addons.dms.tools.file import unique_name
from odoo.fields import Command
from odoo.tools import SQL
from odoo.tools.sql import table_exists

from . import hooks_files, own_texts
from .models.dms_file import numbered_name
from .models.languages import office
from .models.pan_documents_app import DEFAULTS, KEPT_APPS
from .models.pan_documents_setup import (
    COMPANY_FOLDERS,
    RECORD_FOLDERS,
    RECORDS_STORAGE_NAME,
)

_logger = logging.getLogger(__name__)

KEPT = "pan_documents.kept"
ROLE_MODELS = ("dms.storage", "dms.directory", "dms.access.group")


# In a storage of every company, outside the folders of records.
SHARED = """
    JOIN dms_storage s ON s.id = d.storage_id AND s.company_id IS NULL
     AND NOT coalesce(s.inherit_access_from_parent_record, false)
"""


ANALYZED = (
    "dms_directory",
    "dms_file",
    "dms_storage",
    "dms_access_group",
    "pan_dms_file_access_group_rel",
)


def give_statistics(cr):
    """PostgreSQL guesses at a table it has never counted, and its own maintenance
    skips one that stays nearly empty, such as that of *Only for*. With five thousand
    files that guess made each upload three times as slow (2026-12-27)."""
    for table in ANALYZED:
        if table_exists(cr, table):
            cr.execute(SQL("ANALYZE %s", SQL.identifier(table)))


def give_company(cr):
    """Which company the files and folders that are there are for.

    With one company: that one, except the folders of the setup, which every
    company uses. With more, a file is for the company of its owner, or else
    of who made it, when they work in one company only. Of the others, and of
    the folders, nothing says whose they are: they stay open to every company.

    For an update from before 19.0.1.4.0, and for an install after an uninstall.
    """
    cr.execute("SELECT min(id), count(*) FROM res_company")
    company_id, companies = cr.fetchone()
    if companies == 1:
        cr.execute(
            f"""
            UPDATE dms_directory t SET pan_company_id = %s
            FROM dms_directory d {SHARED}
            WHERE d.id = t.id AND t.pan_role IS NULL AND t.pan_company_id IS NULL
            """,
            [company_id],
        )
        cr.execute(
            f"""
            UPDATE dms_file t SET pan_company_id = %s
            FROM dms_directory d {SHARED}
            WHERE d.id = t.directory_id AND t.pan_company_id IS NULL
            """,
            [company_id],
        )
        return
    cr.execute(
        f"""
        UPDATE dms_file t SET pan_company_id = one.company_id
        FROM dms_directory d {SHARED},
             (SELECT user_id, min(cid) AS company_id FROM res_company_users_rel
              WHERE user_id != 1 GROUP BY user_id HAVING count(*) = 1) one
        WHERE d.id = t.directory_id AND t.pan_company_id IS NULL
          AND one.user_id = coalesce(t.pan_owner_id, t.create_uid)
        """
    )
    cr.execute(
        f"""
        SELECT count(*) FROM dms_file t, dms_directory d {SHARED}
        WHERE d.id = t.directory_id AND t.pan_company_id IS NULL
        """
    )
    left = cr.fetchone()[0]
    if left:
        _logger.warning(
            "Documents Pro: %s files stay open to every company, nothing says "
            "which one they are for. A manager can choose it on the file (For "
            "company).",
            left,
        )


def pre_init_hook(env):
    own_texts.keep(env)  # dms can be there already


def post_init_hook(env):
    """Storages, folders, access groups and the mail alias.

    The same call runs on every registry load (`pan.documents.setup`'s
    `_register_hook`), so an app installed later (Sales, Project) gets its
    folder and its Documents button then.
    """
    give_statistics(env.cr)
    setup = env["pan.documents.setup"].sudo()
    params = env["ir.config_parameter"].sudo()
    kept = json.loads(params.get_param(KEPT) or "{}")
    made = setup._pan_made()
    if kept:
        _open_again(env, kept)
        # With more companies, what is in the shared folders now was left there
        # by the uninstall, because it is for all of them.
        if env["res.company"].with_context(active_test=False).search_count([]) == 1:
            _give_company(env)
        params.search([("key", "=", KEPT)]).unlink()
        # What was deleted before the uninstall stays deleted. The buttons went
        # with the module.
        made = {key for key in made if not key.startswith(("button:", "app:"))}
    else:
        if made:
            _recognise(env)
            _give_company(env)
        else:
            params.set_param(DEFAULTS, "1")
        made = set()
    setup._pan_set_made(made)
    setup._pan_ensure()


def _give_company(env):
    env.flush_all()
    give_company(env.cr)
    env.invalidate_all()


# -- uninstall -------------------------------------------------------------


def uninstall_hook(env):
    env = env(su=True)
    kept = {
        model: {
            record.pan_role: record.id
            for record in env[model].search([("pan_role", "!=", False)])
        }
        for model in ROLE_MODELS
    }
    params = env["ir.config_parameter"]
    params.set_param(KEPT_APPS, json.dumps(env["pan.documents.app"]._pan_keep_apps()))
    _end_requests(env)
    _end_links(env)
    kept.update(hooks_files.before(env))
    twins = _split_companies(env)
    kept["only_for"] = _close_only_for(env)
    hooks_files.after(env, kept, twins)
    # Closed until a manager opens them again: who reads the folders of records
    # and who may mail files into the Inbox is decided by this module.
    records = env["dms.storage"].search([("pan_role", "=", "records")])
    records.inherit_access_from_parent_record = False
    inbox = env["dms.directory"].search([("pan_role", "=", "inbox")])
    kept["inbox_contact"] = inbox[:1].alias_contact
    inbox.filtered("alias_name").alias_contact = "followers"
    env["ir.config_parameter"].set_param(KEPT, json.dumps(kept))


def _end_requests(env):
    """The places of files that did not come: nobody can send them any more."""
    for one in env["pan.documents.request"].search([("state", "=", "open")]):
        one._pan_close("cancelled")


def _end_links(env):
    """Every link, also of what is archived. What a link leaves closed is
    decided by this module. What was shared with somebody in person, or with
    every colleague, closes too: only this module knows of it."""
    env["pan.documents.access"].search([]).unlink()
    for model in ("dms.directory", "dms.file"):
        shared = env[model].with_context(active_test=False, pan_provider_echo=True)
        shared.search([("access_token", "!=", False)]).access_token = False
        shared.search(
            [("pan_internal_access", "!=", False)]
        ).pan_internal_access = False


def _move(files, folder):
    """Move files, also archived ones. An archived file can have the name of a
    newer one, and here dms counts both: the archived one gets a number."""
    everyone = files.with_context(active_test=False)
    used = set(folder.with_context(active_test=False).file_ids.mapped("name"))
    names = used.union(everyone.directory_id.file_ids.mapped("name"))
    for dms_file in everyone.sorted("active", reverse=True):
        if dms_file.name in used:
            dms_file.name = numbered_name(dms_file.name, names)
            names.add(dms_file.name)
        used.add(dms_file.name)
    files.write({"directory_id": folder.id})


def _split_companies(env):
    """What is for one company goes to a storage of that company. The folders that
    were made: {(folder, company): new folder}."""
    companies = env["res.company"].with_context(active_test=False).search([])
    if len(companies) < 2:
        return {}
    Directory = env["dms.directory"].with_context(check_name=False)
    File = env["dms.file"].with_context(active_test=False, pan_provider_echo=True)
    twins = {}

    def twin(folder, company):
        key = (folder.id, company.id)
        if key in twins:
            return twins[key]
        values = {
            "name": folder.name,
            "group_ids": [Command.set(folder.group_ids.ids)],
            "inherit_group_ids": folder.inherit_group_ids,
            "category_id": folder.category_id.id,
            "tag_ids": [Command.set(folder.tag_ids.ids)],
        }
        if folder.parent_id:
            values["parent_id"] = twin(folder.parent_id, company).id
        else:
            storage = folder.storage_id
            values["is_root_directory"] = True
            values["storage_id"] = (
                env["dms.storage"]
                .create(
                    {
                        "name": f"{storage.name}: {company.name}",
                        "save_type": storage.save_type,
                        "company_id": company.id,
                    }
                )
                .id
            )
        twins[key] = Directory.create(values)
        return twins[key]

    for company in companies:
        folders = Directory.search(
            [("pan_company_id", "=", company.id)], order="parent_path"
        )
        for folder in folders:
            there = twin(folder, company)
            if folder.alias_name:
                address = {
                    name: folder[name]
                    for name in ("alias_name", "alias_process", "alias_contact")
                }
                folder.alias_name = False
                there.write(address)
        files = File.search([("pan_company_id", "=", company.id)])
        for folder, inside in files.grouped("directory_id").items():
            _move(inside, twin(folder, company))
        env.flush_all()
        env.invalidate_all()
        for folder in reversed(folders):
            if not (folder.with_context(active_test=False).file_ids):
                folder.unlink()
    return twins


def _close_only_for(env):
    """Files that are only for some people go to a folder of their own that
    opens for managers of Documents. {that folder: the access groups}"""
    setup = env["pan.documents.setup"]
    words = office(env)
    managers = env["dms.access.group"].search([("pan_role", "=", "manager")])
    files = (
        env["dms.file"]
        .with_context(active_test=False, pan_provider_echo=True)
        .search([("pan_access_group_ids", "!=", False)])
    )
    closed = {}
    for (folder, groups), inside in files.grouped(
        lambda f: (f.directory_id, f.pan_access_group_ids)
    ).items():
        name = setup._pan_clean_name(
            words._("Only for %s", ", ".join(groups.with_env(words).mapped("name"))),
            words._("Only for"),
        )
        own = env["dms.directory"].create(
            {
                "name": unique_name(name, folder.child_directory_ids.mapped("name")),
                "parent_id": folder.id,
                "inherit_group_ids": False,
                "group_ids": [Command.set(managers.ids)],
                "res_model": folder.res_model,
                "res_id": folder.res_id,
            }
        )
        _move(inside, own)
        closed[own.id] = groups.ids
    return closed


# -- install after an uninstall --------------------------------------------


def _open_again(env, kept):
    """Undo what `uninstall_hook` closed, on what is still there."""
    for model in ROLE_MODELS:
        for role, record_id in kept[model].items():
            env[model].browse(record_id).exists().pan_role = role
    env["pan.documents.app"]._pan_find_records()
    records = env["dms.storage"].search([("pan_role", "=", "records")])
    records.inherit_access_from_parent_record = True
    inbox = env["dms.directory"].search([("pan_role", "=", "inbox")])
    if inbox.alias_name and kept["inbox_contact"]:
        inbox.alias_contact = kept["inbox_contact"]
    hooks_files.versions_back(env, kept)
    for folder_id, group_ids in kept["only_for"].items():
        folder = env["dms.directory"].browse(int(folder_id)).exists()
        groups = env["dms.access.group"].browse(group_ids).exists()
        if not folder or not folder.parent_id:
            continue
        if not groups:
            _logger.warning(
                "Documents Pro: the access groups of folder %s are gone, it "
                "stays closed",
                folder.id,
            )
            continue
        above = folder.parent_id.with_context(active_test=False)
        names = above.file_ids.mapped("name")
        for dms_file in folder.with_context(active_test=False).file_ids:
            name = unique_name(dms_file.name, names, escape_suffix=True)
            names.append(name)
            dms_file.with_context(pan_provider_echo=True).write(
                {
                    "name": name,
                    "directory_id": above.id,
                    "pan_access_group_ids": [Command.set(groups.ids)],
                }
            )
        env.flush_all()
        folder.invalidate_recordset()
        if not folder.child_directory_ids:
            folder.unlink()
    hooks_files.back(env, kept)


def _recognise(env):
    """What an earlier version made and left without `pan_documents.kept`.

    The setting of what the setup made is still there, so it was ours; which
    one it is follows from the name and kind it was given. One that was renamed
    or is there twice is left alone, and the setup makes a new one.
    """

    def ours(model, role, domain):
        found = env[model].search([*domain, ("pan_role", "=", False)], limit=2)
        if len(found) == 1:
            found.pan_role = role
            return found
        if found:
            _logger.warning(
                "Documents Pro: more than one %s could be %r, none is taken",
                model,
                role,
            )
        return env[model]

    ours("dms.access.group", "user", [("name", "=", "Documents user")])
    ours("dms.access.group", "manager", [("name", "=", "Documents manager")])
    company = ours(
        "dms.storage",
        "company",
        [("name", "=", "Company"), ("save_type", "=", "file")],
    )
    records = ours(
        "dms.storage",
        "records",
        [("name", "=", RECORDS_STORAGE_NAME), ("save_type", "=", "attachment")],
    )
    root = [("is_root_directory", "=", True)]
    top = company and ours(
        "dms.directory",
        "company",
        [*root, ("storage_id", "=", company.id), ("name", "=", "Company")],
    )
    for role, name in COMPANY_FOLDERS if top else ():
        ours("dms.directory", role, [("parent_id", "=", top.id), ("name", "=", name)])
    for model, spec in RECORD_FOLDERS.items() if records else ():
        ours(
            "dms.directory",
            spec["role"],
            [*root, ("storage_id", "=", records.id), ("res_model", "=", model)],
        )
