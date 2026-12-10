# Documents Pro for Odoo Community

One place for every file, on Odoo 19 Community. The module `pan_documents`
builds on the OCA document management system (`OCA/dms`, branch 19.0) and
adds what a small company expects from a documents app: a folder per
customer, project and order that fills itself from the chatter, files that
arrive by mail, and access that follows the record.

![All files, by folder](docs/screenshots/files.png)

## What you get

From OCA `dms`, as is:

- Storages, folders, files, tags and categories, with a kanban and list of
  files and a folder tree beside it
- Upload, preview, lock, move and share files; a portal for shared folders
- Access groups that say who may read, create, change and delete in a folder
- Attachment storage: a folder per record, holding the record's own
  attachments, readable by whoever can read the record
- A mail alias on a folder that turns attachments into files

Added here:

- **A working setup on install.** Two storages:
  - *Company*, kept in the filestore, with the folder `Company` and in it
    `Inbox` and `Purchases`. Two access groups decide who gets in:
    **Documents user** (the dms User group: read, add and change) and
    **Documents manager** (the dms Manager group: also delete).
  - *Records*, linked to the chatter, with a top folder per app:
    `Customers`, `Projects` and `Sales`.
  dms's own "create a storage, a folder, a file" onboarding is marked done.
- **A folder per record, the moment it is created.** A company contact goes
  into `Customers`, a project into `Projects`, a quotation into `Sales`.
  Project and Sales are optional: their folder and button appear when the
  app is installed, also when it is installed after this module. A person
  (not a company) gets a folder with their first file or when someone
  presses Documents.
- **The chatter fills the folder.** A file sent or logged in the chatter of
  those records shows up in the record's folder. It is the same attachment,
  not a copy, and its size is filled in (dms leaves it at 0).
- **Files by mail.** Each attachment of a mail to
  `documents@<your alias domain>` becomes a file in `Inbox`. Only known
  contacts may send (the alias accepts authenticated partners).
- **Access follows the record.** A file in a record's folder is readable by
  exactly the people who can read the record: a salesperson who sees only
  their own orders does not see the files of a colleague's order, and a
  private project's files stay with its members.
- **A Documents button** on the contact, project and sales order form,
  opening that record's folder.
- **Logos are not documents.** The value of an image field (a contact's
  logo) is stored as an attachment too; it no longer becomes a dms file.

![A customer with the Documents button](docs/screenshots/customer-form.png)

![The customer's folder](docs/screenshots/customer-documents.png)

![A quotation](docs/screenshots/sale-order-form.png)

![A project](docs/screenshots/project-form.png)

![The Inbox, filled by mail](docs/screenshots/inbox.png)

![The Inbox folder and the mail it came from](docs/screenshots/inbox-folder.png)

### Why two storages

dms requires every folder in an attachment storage to belong to a record.
`Inbox` and `Purchases` belong to no record, so they live in the Company
storage; the record folders live in the Records storage. Both show in the
same folder tree.

## A seam for a cloud drive

SharePoint and OneDrive sync is the next step, and it plugs in here. The
abstract model `pan.documents.storage.provider` has four methods:
`_upload(file)`, `_rename(file, old_name)`, `_delete(file)` and
`_list(folder)`. A storage names its provider in `pan_provider_model`
(Settings in developer mode: Documents, Storages); from then on every file
created, renamed, given new content or deleted in that storage is passed to
it, and the provider's id for the file is kept in `pan_remote_ref`. Odoo
stays the source; the provider mirrors. No provider ships in this module.
`pan.documents.storage.provider.fake` is the test double: it keeps files in
memory and records every call.

## Layout

| Path | What it is |
|---|---|
| `pan_documents/` | The Odoo module (technical name `pan_documents`) |
| `tools/ci_test.sh` | Installs the module with Sales and Project in a fresh database, runs its tests and OCA dms's, then uninstalls it and checks the uninstall was clean. Docker by default; `ODOO_SRC=` for a local Odoo |
| `tools/ci_version_bump.sh` | Fails when the module changed and its version did not go up |
| `docs/screenshots/` | The screens above, from a seeded database |

## Dependencies

From [OCA/dms](https://github.com/OCA/dms), branch 19.0: `dms` (tested
against `665fba25`). It must be on the addons path. `mail` comes with
Community. Sales and Project are used when installed and are not required.

## Uninstalling

Uninstalling Documents Pro keeps every storage, folder and file: they
belong to dms. The Documents buttons go, and new records no longer get a
folder on creation (dms still makes one with their first attachment).

## Branches

`main` is the source. `19.0` is the release branch for Odoo 19 and is
what servers install from. A release is a PR from `main` into `19.0`.

## License

The code in this repository is LGPL-3.0 (`LICENSE`). It contains no code
from OCA or from Odoo Enterprise. OCA `dms` is LGPL-3.0 as well.
