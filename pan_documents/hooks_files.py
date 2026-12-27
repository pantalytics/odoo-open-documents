# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""What an uninstall does with the trash, versions, shortcuts and personal folders,
and how an install after that finds them again. Called by `hooks.py`.

dms has no archived folders, so a folder in the trash would be back in the tree: it
is closed to all but the managers of Documents. A file in the trash stays archived.
A version becomes a file in the folder "Earlier versions" next to its file. A shortcut
goes; it held nothing. A personal folder has an access group of dms, which stays.
"""

import os

from odoo import fields
from odoo.addons.dms.tools.file import unique_name
from odoo.fields import Command

from .models.dms_file import numbered_name
from .models.languages import office

TRASH = ("pan_trash_date", "!=", False)


def before(env):
    """First, while every folder is where it was."""
    Directory = env["dms.directory"].with_context(active_test=False)
    File = env["dms.file"].with_context(active_test=False, pan_provider_echo=True)
    kept = {
        "personal": {
            folder.id: folder.pan_personal_user_id.id
            for folder in Directory.search([("pan_personal_user_id", "!=", False)])
        },
        "trash_files": [
            [f.id, f.pan_trashed_with_id.id, f.pan_trash_archived]
            for f in File.search([TRASH])
        ],
        "left": env["ir.attachment"].search([("pan_left_documents", "=", True)]).ids,
    }
    shortcuts = File.search([("pan_shortcut_id", "!=", False)])
    kept["shortcuts"] = [
        [f.pan_shortcut_id.id, f.directory_id.id, f.name, f.pan_company_id.id]
        for f in shortcuts
        if not f.pan_trash_date and not f.pan_shortcut_id.pan_trash_date
    ]
    shortcuts.unlink()
    kept["trash_folders"] = _close_trash(env)
    env.flush_all()
    return kept


def _managers(env):
    return env["dms.access.group"].search([("pan_role", "=", "manager")])


def _close_trash(env):
    """[[folder, went with, inherits, access groups, address]]"""
    Directory = env["dms.directory"].with_context(check_name=False)
    folders = Directory.with_context(active_test=False).search(
        [TRASH], order="parent_path"
    )
    managers = _managers(env)
    kept = []
    for folder in folders:
        kept.append(
            [
                folder.id,
                folder.pan_trashed_with_id.id,
                folder.inherit_group_ids,
                folder.group_ids.ids,
                folder.alias_name,
            ]
        )
        siblings = [("parent_id", "=", folder.parent_id.id)]
        if folder.is_root_directory:
            siblings.append(("storage_id", "=", folder.storage_id.id))
        names = Directory.search(siblings).mapped("name")
        values = {
            "active": True,
            "pan_trash_date": False,
            "pan_trashed_with_id": False,
            "name": unique_name(folder.name, names),
            "inherit_group_ids": False,
            "group_ids": [Command.set(managers.ids)],
        }
        if folder.alias_name:
            values["alias_name"] = False
        folder.write(values)
    return kept


def after(env, kept, twins):
    """Last, when everything is in the folder it stays in. `twins`: the folders
    that were made for one company, {(folder, company): new folder}."""
    new = {}
    for (folder_id, company_id), folder in twins.items():
        new.setdefault(folder_id, folder.id)
        new[folder_id, company_id] = folder.id
    there = set(env["dms.directory"].search([]).ids)

    def now(folder_id, company_id=None):
        if (folder_id, company_id) in new:
            return new[folder_id, company_id]
        return folder_id if folder_id in there else new.get(folder_id)

    for one in kept["trash_folders"]:
        one[0], one[1] = now(one[0]), one[1] and now(one[1])
    for one in kept["trash_files"]:
        one[1] = one[1] and now(one[1])
    for one in kept["shortcuts"]:
        one[1] = now(one[1], one[3])
    kept["versions"] = _versions_as_files(env)


def _versions_as_files(env):
    """[[new file, the file it was a version of, name, replaced on, replaced by]]"""
    words = office(env)
    File = env["dms.file"].with_context(
        active_test=False, pan_provider_echo=True, mail_create_nolog=True
    )
    kept, folders, names = [], {}, {}
    for version in env["pan.documents.version"].search([], order="id"):
        dms_file = File.browse(version.file_id.id)
        above = dms_file.directory_id
        folder = folders.get(above)
        if not folder:
            taken = above.child_directory_ids.mapped("name")
            folder = folders[above] = env["dms.directory"].create(
                {
                    "name": unique_name(words._("Earlier versions"), taken),
                    "parent_id": above.id,
                    "res_model": above.res_model,
                    "res_id": above.res_id,
                }
            )
            names[folder] = set()
        stem, extension = os.path.splitext(version.name)
        name = f"{stem[:150]} ({version.create_date.date()}){extension}"
        name = numbered_name(name, names[folder])
        names[folder].add(name)
        content = env["ir.attachment"].search(
            [
                ("res_model", "=", version._name),
                ("res_id", "=", version.id),
                ("res_field", "=", "content"),
            ],
            limit=1,
        )
        if not content:
            continue
        new = File.create(
            {
                "name": name,
                "directory_id": folder.id,
                "attachment_id": False,
                "active": dms_file.active,
                "pan_owner_id": dms_file.pan_owner_id.id,
                "pan_company_id": dms_file.pan_company_id.id,
            }
        )
        new._pan_adopt_attachment(content.id, [version._name])
        date = fields.Datetime.to_string(version.create_date)
        kept.append([new.id, dms_file.id, version.name, date, version.create_uid.id])
    return kept


# -- install after an uninstall --------------------------------------------


def versions_back(env, kept):
    Version = env["pan.documents.version"]
    File = env["dms.file"].with_context(active_test=False, pan_provider_echo=True)
    folders = env["dms.directory"]
    for file_id, of_id, name, date, user_id in kept.get("versions", ()):
        dms_file, of_file = File.browse(file_id).exists(), File.browse(of_id).exists()
        if not dms_file or not of_file:
            continue
        content = env["ir.attachment"].search(
            [
                ("res_model", "=", "dms.file"),
                ("res_id", "=", file_id),
                ("res_field", "=", "content_file"),
            ],
            limit=1,
        )
        if not content:
            continue
        version = Version.create(
            {
                "file_id": of_id,
                "name": name,
                "size": dms_file.size,
                "checksum": dms_file.checksum,
                "mimetype": dms_file.mimetype,
            }
        )
        dms_file._pan_share_attachment(
            content.id, "content", (Version._name, version.id)
        )
        env.cr.execute(
            """
            UPDATE pan_documents_version SET create_date = %s,
                   create_uid = (SELECT id FROM res_users WHERE id = %s)
            WHERE id = %s
            """,
            [date, user_id, version.id],
        )
        folders |= dms_file.directory_id
        dms_file.unlink()
    env.flush_all()
    env.invalidate_all()
    for folder in folders.with_context(active_test=False):
        if not folder.file_ids and not folder.child_directory_ids:
            folder.unlink()


def back(env, kept):
    """The days in the trash start again: nothing is deleted right after an
    install because of the time without this module."""
    Directory = env["dms.directory"].with_context(check_name=False)
    File = env["dms.file"].with_context(active_test=False, pan_provider_echo=True)
    users = env["res.users"].with_context(active_test=False)
    for folder_id, user_id in kept.get("personal", {}).items():
        folder = Directory.browse(int(folder_id)).exists()
        folder.pan_personal_user_id = users.browse(user_id).exists()
    env["ir.attachment"].browse(kept.get("left", [])).exists().pan_left_documents = True

    now = fields.Datetime.now()
    managers = _managers(env)
    trashed = Directory.browse()
    for folder_id, with_id, inherits, group_ids, alias in kept.get("trash_folders", ()):
        folder = Directory.browse(folder_id or []).exists()
        # One that a manager opened meanwhile is in use again, and what is below it.
        closed = not folder.inherit_group_ids and folder.group_ids == managers
        if not folder or not closed or (with_id and with_id not in trashed.ids):
            continue
        trashed |= folder
        values = {
            "active": False,
            "pan_trash_date": now,
            "pan_trashed_with_id": with_id,
            "inherit_group_ids": inherits,
            "group_ids": [
                Command.set(env["dms.access.group"].browse(group_ids).exists().ids)
            ],
        }
        taken = [("alias_name", "=", alias)]
        if alias and not env["mail.alias"].search_count(taken, limit=1):
            values["alias_name"] = alias
        folder.write(values)
    for file_id, with_id, archived in kept.get("trash_files", ()):
        dms_file = File.browse(file_id).exists()
        if dms_file and not dms_file.active:
            dms_file.write(
                {
                    "pan_trash_date": now,
                    "pan_trashed_with_id": with_id in trashed.ids and with_id,
                    "pan_trash_archived": archived,
                }
            )
    for original_id, folder_id, name, company_id in kept.get("shortcuts", ()):
        original = File.browse(original_id).exists()
        folder = Directory.browse(folder_id or []).exists()
        if original and folder:
            File.with_context(pan_free_names=True).create(
                {
                    "name": name,
                    "directory_id": folder.id,
                    "pan_shortcut_id": original.id,
                    "attachment_id": False,
                    "pan_company_id": env["res.company"].browse(company_id).exists().id,
                }
            )
    env.flush_all()
