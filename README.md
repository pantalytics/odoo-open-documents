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
    per app: `Customers`, `Projects`, `Sales` and `Work Orders`.
  dms's own "create a storage, a folder, a file" onboarding is marked done.
  All of it is made once: a folder or access group you delete stays deleted,
  also after an upgrade. Without the folder of an app,
  new files of that app stay in the chatter and no longer reach Documents.
- **A folder per customer, project and order.** A company contact gets
  its folder in `Customers` when it is created, a project in `Projects`.
  A quotation gets its folder in `Sales` when it is confirmed, a work order in
  `Work Orders` with its first file, such as the report the customer signed.
  Project, Sales and Field Service (OCA `fieldservice`, with or without
  `pan_field_service`) are optional: their folder and button appear when the app
  is installed, also when it is installed after this module. Anything else
  (a person, a quotation, a contact made by a portal user or a website
  visitor) gets a folder with its first file, or when someone presses
  Documents. Rename the company, project or order and its folder follows.
  Delete it and dms removes the folder and its files.
- **The chatter fills the folder.** A file sent or logged in the chatter of
  those records shows up in the record's folder. It is the same attachment,
  not a copy, and its size is filled in (dms leaves it at 0). Pressing
  Documents also brings in the files the record had before.
- **Files by mail.** Each attachment of a mail to
  `documents@<your alias domain>` becomes a file in `Inbox`. Only
  colleagues can send there: the sender's address has to belong to an
  internal user. Customers and suppliers are refused, even when they are
  in your contacts, because anyone can put any address in a From line.
  To file a supplier's invoice, forward it. An answer to a mail from a folder
  follows the same rule: its attachments become files only when the sender
  may mail to that folder's address, or to the one of the first folder above
  it that has an address. Without any address, that is colleagues only. A
  manager chooses a folder's address and who may send there.
- **Access follows the record, for your own people.** A colleague can read
  a file in a record's folder when they can read the record: a salesperson
  who sees only their own orders does not see the files of a colleague's
  order, and a private project's files stay with its members. Portal users
  (customers who log in to your portal) see none of these folders, not
  even those of their own company or orders: a file logged as an internal
  note stays internal. No link opens these folders or the files in them,
  for the same reason. To give a customer files, put them in a folder under
  `Company` and share that with a link.
- **Managers say who opens a folder.** Access groups, and the groups of a
  folder, are for people with the Documents manager right. Everyone else can
  make, rename, fill and copy folders, and a new folder opens for the people
  of the folder it is in. They can move a folder too, as long as that gives
  nobody rights in it they did not have. Top folders and mail addresses are for
  a manager as well. So are storages; which models an attachment storage is
  linked to (*Linked Models*) is for who manages Odoo's access rights. Size, checksum and path follow from the file and its folder:
  nobody fills them in.
- **A link opens what the folder opens.** The link of a shared folder opens
  the files and subfolders that everyone in that folder can open. It does not
  open or name a subfolder with access of its own, a file marked *Only for*,
  or what is for one company.
  A visitor with the link reads and downloads; the messages of colleagues stay
  inside. An archived file is closed. A link can end on a date (*Link ends on*,
  under Access Information), and *Stop Sharing* closes it now: sharing again
  makes another link. A link also ends when someone loses access to what it is
  for: the file or folder moves to a more closed folder, gets *Only for*, other
  groups or another company, or a folder above it or its storage does. A note on
  it says so. Taking a person out of an access group ends no link: use
  *Stop Sharing*.
- **Files keep coming in.** A file with a name that is taken, or that dms does
  not take, gets another name: a second `scan.pdf` becomes `scan(1).pdf`, by
  upload, mail, chatter and portal alike. In dms the message or mail it came
  with was refused. A picture Odoo cannot read gets an icon. An attachment that
  is too large, or of a type that is not allowed, stays out of Documents: the
  mail or message keeps it, and a note names it.
- **An upload that says what went wrong.** Files go one by one. One that is
  too large or did not arrive is named, and the others are in.
- **More than one company.** `Company`, `Inbox` and `Purchases` are shared,
  and what someone adds there is for the company they are working in: people
  of the other companies do not see it. What is in a folder of one company is
  of that company, and what is moved or copied out of a record's folder is for
  the company of that record. A manager can open a file or folder to every company, or
  give it to another (*For company*). The folders of customers, projects and
  orders follow the record. With one company you see none of this.
- **Share with one person.** A file or folder, to look or to edit, until a date,
  with a mail. A link can have a password, and one of a folder can take uploads.
  Only who may share gets a link.
- **Ask for a file.** A customer or colleague gets a mail with a link to one place,
  a due date and a reminder. The link opens nothing else.
- **My Drive, Shared with me, Recent, Starred, Trash.** A file or folder in the
  trash is closed for everybody, also by its links, and comes back as it was. It is
  deleted after 30 days, a setting.
- **Versions.** New content keeps the old: open, download, restore. The last 20.
- **Move, duplicate, rename, shortcuts, zip, split and merge PDFs.**
- **Every app's files.** *File Centralization* under Configuration has a switch per
  app: products, purchase, expenses, employees, applicants and any other. With
  Accounting, bills and invoices are filed per journal (`pan_documents_account`).
  On an existing database the new ones are off.
- **From a file to work.** Buttons per folder: a bill, an invoice, a credit note, a
  task, a product, a signature (`pan_documents_sign`, with Open Sign).
- **A Documents button** on the contact, project, sales order and work order form,
  opening that record's folder, for colleagues who have the Documents app.
- **More about a file.** Its owner, a contact and the record it is about. A
  link to a page elsewhere can be kept between the files.
- **Only for.** A file can be open to fewer people than its folder: choose
  the access groups under *Only for*. It narrows, it never widens: whoever
  cannot open the folder cannot open the file. An access group that is in use
  there cannot be deleted, because the files would open.
- **Access groups count everyone.** An access group on a user group also
  holds the people who have that group through another one. An administrator
  is an internal user that way; in dms a folder for internal users was closed
  to them.
- **Moving a file asks for the right to add.** A file goes into another
  folder only when you may add files there. In dms it was enough to be able
  to change the file.
- **A record keeps its own attachment.** A file can point at the attachment
  of a record, such as the PDF of a bill. Deleting the file leaves the
  record's attachment where it is, whichever folder the file is in by then.
  In the folder of a customer, project or order the file is the attachment:
  new content shows in the chatter, and deleting the file deletes the
  attachment. The app of the record can refuse both: with `pan_field_service` a
  technician cannot change a signed report, and what the office changes is noted
  on the order.
- **A lock is not for ever.** A manager who may change a file can unlock it for
  a colleague who is away or gone. In dms only the one who locked it could.
- **A copy is a copy.** A copied file has its own content, and so has a file
  that is moved out of a customer's folder: it stays when the customer, or
  the attachment in the chatter, is deleted. A copied folder keeps the
  names in it, so a folder with forms can be copied for each project. The folder
  of a customer, project or order cannot be put into the one of another.
- **Dutch.** All words of this app, and those of `dms` on its screens, which has
  no Dutch of its own. The page of a shared link is in the language of the
  visitor. The folders made on install and the notes in the chatter are one text
  for everybody: in the language most colleagues use. Folders that are there keep
  their name and a later one goes with them in English; a group you renamed
  yourself keeps its name too.
- **Merged contacts keep their files.** The folder of the contact that goes
  is emptied into the folder of the one that stays.
- **Logos are not documents.** The value of an image field (a contact's
  logo) is stored as an attachment too; it no longer becomes a dms file.

![A customer with the Documents button](docs/screenshots/customer-form.png)

![The customer's folder](docs/screenshots/customer-documents.png)

![A quotation](docs/screenshots/sale-order-form.png)

![A project](docs/screenshots/project-form.png)

![The Inbox, filled by mail](docs/screenshots/inbox.png)

![The Inbox folder and the mail it came from](docs/screenshots/inbox-folder.png)

## Against Odoo Enterprise

[docs/PARITY.md](docs/PARITY.md) compares this app with the public documentation of
Odoo Enterprise 19, feature by feature, with the reason for what is not here:
spreadsheets, payslips and paid AI are the ones most people ask for.

Good to know, all of it how dms works:

- A manager can change who is in an access group, and so open any folder.
- A folder and a file in it keep names unique, also among files you cannot
  see. Typing a name that is taken is refused.
- The path of a file names the folders above it, also when you cannot open
  those.
- The small picture on a file card is the person who made the file, not its
  owner.
- In the folder of a customer, project or order you add files, not subfolders.
- A file you move out of the folder of a customer, project or order stays in the
  chatter there.

## Why two storages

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
| `pan_documents_account/`, `pan_documents_sign/` | Installed by themselves with Accounting and with Open Sign |
| `tools/ci_test.sh` | Installs the module with Sales, Project and OCA Field Service in a fresh database, runs its tests and OCA dms's, then uninstalls it and checks the uninstall was clean. Docker by default; `ODOO_SRC=` for a local Odoo |
| `tools/e2e/run.sh` | Works through [the scenarios](docs/SCENARIOS.md) over HTTP and in a browser (Node, Playwright) against a throwaway Odoo with demo data |
| `tools/ci_version_bump.sh` | Fails when the module changed and its version did not go up |
| `docs/screenshots/` | The screens above, from a seeded database |

## Dependencies

From [OCA/dms](https://github.com/OCA/dms), branch 19.0: `dms` (tested
against `d693679e`). It must be on the addons path. `mail` comes with
Community. Sales, Project and Field Service are used when installed and are not required.

## Uninstalling

Stars, Recent, owners, shares with a person and requests are gone after an uninstall; what is
in the trash and earlier versions open for managers only.

Uninstalling Documents Pro keeps every storage, folder and file: they
belong to dms. The Documents buttons go, and new records no longer get a
folder on creation (dms still makes one with their first attachment).

The rules this app adds go too, so the uninstall first closes what only they
kept closed:

- The folders of customers, projects and orders open for nobody in Documents.
  The files are still on the records, in the chatter. A manager can open the
  folders again on the storage (*Inherit permissions from related record*).
  Portal users then see the files of every record they can open, those of
  internal notes included.
- Files marked *Only for* go to a subfolder "Only for ..." that opens for
  Documents managers.
- With more than one company, what is for one company goes to a storage of
  that company, with the same folders.
- Every link to a file or folder ends. Share again what should stay shared.
- `documents@` takes no mail until a manager chooses who may send there.

Installing it again finds its own storages, folders and access groups, also
renamed, opens the folders of records as before and puts the *Only for* files
back. The storages per company stay. After an uninstall of version 1.3.0 or
older, which closed nothing, it finds them by the names they were made with;
who a file was *Only for* is not known any more then.

## Branches

`main` is the source. `19.0` is the release branch for Odoo 19 and is
what servers install from. A release is a PR from `main` into `19.0`.

## License

The code in this repository is LGPL-3.0 (`LICENSE`). It contains no code
from OCA or from Odoo Enterprise. OCA `dms` is LGPL-3.0 as well.

Written by Rutger's AI agent (Pantalytics), not reviewed by a human.
