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
  - *Customers and projects*, linked to the chatter, with a top folder
    per app: `Customers`, `Projects` and `Sales`.
  dms's own "create a storage, a folder, a file" onboarding is marked done.
- **A folder per customer, project and order.** A company contact gets
  its folder in `Customers` when it is created, a project in `Projects`.
  A quotation gets its folder in `Sales` when it is confirmed. Project and
  Sales are optional: their folder and button appear when the app is
  installed, also when it is installed after this module. Anything else
  (a person, a quotation, a contact made by a portal user or a website
  visitor) gets a folder with its first file, or when someone presses
  Documents. Rename the company, project or order and its folder follows.
  Delete it and dms removes the folder and its files.
- **The chatter fills the folder.** A file sent or logged in the chatter of
  those records shows up in the record's folder. It is the same attachment,
  not a copy, and its size is filled in (dms leaves it at 0).
- **Files by mail.** Each attachment of a mail to
  `documents@<your alias domain>` becomes a file in `Inbox`. Only
  colleagues can send there: the sender's address has to belong to an
  internal user. Customers and suppliers are refused, even when they are
  in your contacts, because anyone can put any address in a From line.
  To file a supplier's invoice, forward it.
- **Access follows the record, for your own people.** A colleague can read
  a file in a record's folder when they can read the record: a salesperson
  who sees only their own orders does not see the files of a colleague's
  order, and a private project's files stay with its members. Portal users
  (customers who log in to your portal) see none of these folders, not
  even those of their own company or orders: a file logged as an internal
  note stays internal. To give a customer files, share a folder with a
  link.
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
storage. The folders of customers, projects and orders live in the other
storage. Both show in the same folder tree.

## A seam for a cloud drive

SharePoint and OneDrive sync is the next step, and it plugs in here. The
abstract model `pan.documents.storage.provider` has five methods:
`_upload(file)`, `_rename(file, old_name)`, `_move(file, old_folder)`,
`_delete(file)` and `_list(folder)`. A storage names its provider in
`pan_provider_model` (Settings in developer mode: Documents, Storages).
From then on every file created, renamed, moved, given new content or
deleted in that storage is passed to it, and the provider's id for the
file is kept in `pan_remote_ref`. A file moved to a storage with another
provider, or none, is deleted at the old one and uploaded to the new one.
Odoo stays the source; the provider mirrors.

A call runs in the user's transaction, in a savepoint. If it fails, the
error is logged and kept on the file (`pan_sync_error`), and the user's
upload, chatter post or mail still goes through. Because the transaction
can still roll back after a call, a real provider queues its change and
sends it after the commit; the docstring of the abstract model has the
details. No provider ships in this module.
`pan.documents.storage.provider.fake` is the test double: it keeps files in
memory, records every call, and can be told to fail.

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
