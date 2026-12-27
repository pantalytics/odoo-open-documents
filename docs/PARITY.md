# Documents against Odoo Enterprise 19

Every feature the public Odoo 19 documentation describes for the Enterprise app
Documents (odoo.com/documentation/19.0, Productivity, Documents; read December
2026), against what this repository does. We build from that documentation, never
from Enterprise's code.

- **there**: does what the documentation describes
- **partly**: does the main thing, the last column says what is missing
- **not doing**: a choice, with the reason

"Core" is `pan_documents` with OCA `dms`. The other modules here are
`pan_documents_account` and `pan_documents_sign`.

## Finding files

| Enterprise | Status | Here | Remark |
|---|---|---|---|
| Sections: My Drive, Shared with me, Recent, Trash | there | core | And Starred. On a phone they scroll sideways |
| Sections All and Company | partly | core | No sections: every folder is in the tree, with `Company` on top |
| Folder tree, kanban, list, search | there | core | |
| Preview of PDF, picture, video, sound, text | there | core | Office files are for download, the preview says so |
| Details and tags beside the files | partly | core | On the form of the file or folder, not in a panel beside the list |
| Stars on files and folders | there | core | |
| Activities and an activity view | there | core | |
| Tags | there | core | With categories |

## Putting files in

| Enterprise | Status | Here | Remark |
|---|---|---|---|
| Upload, drop, scan on a phone | there | core | Files, not a folder from the desktop |
| Link to a page elsewhere | there | core | New, Link |
| Request a file, with due date, reminder, activity | there | core | Also from the chatter of a record; a personal link that opens nothing else |
| Email alias on a folder, with tags and an activity | there | core | A mail without a file is kept as well |
| Who may mail to that address | there | core | Colleagues only until a manager says otherwise |
| Spreadsheets | not doing | | Odoo's spreadsheet app is Enterprise only. OCA has one, a separate app |

## Working with files

| Enterprise | Status | Here | Remark |
|---|---|---|---|
| Rename, move, duplicate, download, lock | there | core | |
| Shortcut to a file | there | core | Files only, not folders |
| Versions: open, download, restore, delete | there | core | The last 20, a setting, and the last one a colleague made |
| Download a folder or a selection as zip | there | core | Up to 1000 MB, `pan_documents.zip_max_mb` |
| Trash, emptied after 30 days | there | core | A setting. An archived file goes only with its folder |
| Split a PDF, merge PDFs | there | core | A signed or protected PDF is refused |
| Copy the link | there | core | |

## Sharing

| Enterprise | Status | Here | Remark |
|---|---|---|---|
| Share a file or folder with a person, viewer or editor | there | core | Who has no Documents app can only be a viewer |
| End date per person, notify by mail | there | core | |
| General access: colleagues, and who has the link | there | core | Only a manager sets it for colleagues |
| Upload through a link | there | core | On folders. Nothing is ever overwritten; 100 files a day |
| Password on a link | there | core | |
| Who opened it last | partly | core | Visits of the portal and of a link |
| "Discoverable" as a setting of its own | not doing | | Who may open a file finds it. A third state is hard to explain and easy to get wrong |
| Documents on the customer's portal | there | core | |

## Files of the other apps

| Enterprise | Status | Here | Remark |
|---|---|---|---|
| Accounting, per journal, with tags | there | account | Who may not read the bill sees neither file nor name |
| Employees | there | core | A folder per employee, for HR officers only. Off until a manager switches it on |
| Contracts, payslips | not doing | | Payroll is Enterprise only |
| Projects, sales orders, products, purchase, expenses, recruitment, field service | there | core | A folder per record, access follows the record |
| Any other app | there | core | A manager adds it under File Centralization |
| Earlier files of an app | there | core | On request, newest first |
| Add to Documents, Add from Documents in the chatter | there | core | Not in the full screen message window |

## Actions on files

| Enterprise | Status | Here | Remark |
|---|---|---|---|
| Actions per folder | there | core | Also for the folders below |
| Create a vendor bill, customer invoice, credit note | there | account | |
| Bank statement from a file | not doing | | Community cannot import statements; OCA's import is an app of its own. The files on a statement are in the folder of its journal |
| Create a task, a product | there | core | |
| Request a signature | there | sign | With `pan_sign`; the signed copy comes back to the folder |
| Rules when a file arrives | partly | core | Odoo's Automation Rules on files. No button for it on the folder: that is Studio |
| Reading bills, sorting by AI | not doing | | Paid services of Odoo. An AI module can use the automation rules |

## What we do that the documentation does not mention

A folder per customer, project and order that keeps the name of its record, access
that follows the record, *Only for* on one file, links that end by themselves when a
file moves to a more closed place, names that never clash, a seam for a cloud drive,
an uninstall that opens nothing, and Dutch for all of it.

## Data that comes from an Enterprise database

Enterprise keeps files and folders in one table, here they are `dms.file` and
`dms.directory`. For who fills these apps from another database:

- **File**: `name`, `directory_id`, `tag_ids`, `pan_owner_id`, content through
  `_pan_adopt_attachment`, which takes the attachment over without copying it.
  `pan_trash_date` for what is in the trash, `pan_shortcut_id` for a shortcut,
  `pan_star_user_ids`, `pan.documents.version` for earlier content.
- **Folder**: `parent_id`, `pan_arrival_activity_type_id`, `_user_id`, `_days` and
  `_tag_ids` for what a mail address does. The own folder of a person comes from
  `pan.documents.setup._pan_personal_folder(user, make=True)`.
- **Access of a person**: a line in `pan.documents.access` with `partner_id`, `role`
  (`view` or `edit`), `expiration_date` and `directory_id` or `file_id`.
- **General access**: `pan_internal_access` and the link of dms, with
  `pan_link_upload` for a link that is an editor. Set `pan_link_user_id` then: what
  comes in has that person as its owner. Links get another address.
- **Requests**: `pan.documents.request` with `partner_id`, `due_date`, `state`.
- **Files per app**: a line in `pan.documents.app` with `enabled`, `tag_ids`. An
  update leaves the new apps off.
- `pan_documents_account` and `pan_documents_sign` are installed by the update.

Written by Rutger's AI agent (Pantalytics), not reviewed by a human.
