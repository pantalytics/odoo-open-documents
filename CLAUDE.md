# pan_documents

Documents for Odoo 19 Community, the module `pan_documents`, on top of OCA's
`dms`. One of the gap apps (odoo-mcp-pro-admin `docs/plans/gap-apps.md`):
depend on the OCA, never copy it.

## Checks

```bash
tools/ci_test.sh                                  # Docker: official odoo:19.0 image
OCA_DMS=/path/to/oca/dms ODOO_SRC=/path/to/odoo ODOO_PYTHON=/path/to/python tools/ci_test.sh   # no Docker
BASE_REF=origin/main tools/ci_version_bump.sh
ruff check . && ruff format --check .
BASE=http://127.0.0.1:8069 DB=documents tools/e2e/run.sh   # docs/SCENARIOS.md, against a throwaway Odoo
```

`ci_test.sh` installs Sales, Project and OCA Field Service too, runs OCA dms's tests next to
ours, and uninstalls the module at the end. A test that needs an app skips
itself with "pan_documents: <app> is not installed", and the script fails on
that line, so a skip cannot pass quietly.

## Rules

- Fields we add to OCA or Odoo models carry the `pan_` prefix.
- Sales, Project and Field Service are never dependencies. Their models are met through
  `RECORD_FOLDERS` in `models/pan_documents_setup.py` and the `base.create`
  and `base.write` overrides; their Documents button is a view made in Python with an xml id
  of this module (`noupdate`), so an uninstall removes it.
- Storages, folders and access groups have no xml id of this module: they
  hold customer files and belong to dms, and an uninstall must not delete
  them. They are found again by `pan_role`, which goes with the module:
  `uninstall_hook` writes it to the setting `pan_documents.kept`.
- A rule of ours that keeps something closed goes with the module. What it
  kept closed is closed in `uninstall_hook` with what dms has, and opened
  again in `post_init_hook`.
- Who opens a folder is decided by a manager of Documents only. The checks are
  `_pan_decides_access` in `models/dms_security_mixin.py` and what calls it;
  a new way to say who opens something goes through that.
- `pan.documents.setup._pan_ensure()` must stay idempotent: it runs on
  install and on every registry load.
- A cloud drive is a `pan.documents.storage.provider`, never code in
  `dms.file`. No Microsoft Graph code in this repository yet.
- Bump `version` in `pan_documents/__manifest__.py` on every change to the
  module.
- Every text has Dutch: ours in `i18n/nl.po`, what the screens of dms say in
  `i18n_extra/nl.po`, what dms says from Python in `models/dms_words.py`. Export the
  `.pot` from a fresh database with Sales, Project and Field Service, never one a
  test or a person used. A text for everybody (a folder, a note) goes through `models/languages.py`.
- English for code, commits and docs. No em-dashes in user-facing text.
  Public repository: no customer names.

## Odoo Enterprise's code

Odoo Enterprise's code is confidential: never open, search, copy, quote or
summarize it, even if you can reach it. That covers `odoo/enterprise`, `+e`
source archives, the files of an Enterprise database or container, and pieces
of it in a chat, issue or search result. The same goes for another vendor's
app for the same job.

Work from Odoo's public documentation (note the page and the date in
`docs/PARITY.md`), Community's code, OCA code within its licence and with
credit, and what users say they need. Names and types of fields in a database
that is migrated are for the migration only.

If you did see some of it: stop, change nothing in this repository, and report
what you saw. Never remove a `Claude-Session` line from a commit.
