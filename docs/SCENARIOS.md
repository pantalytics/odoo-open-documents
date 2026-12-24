# Scenarios

What people do with Documents, also when it goes wrong. `http` and `browser`
run with `tools/e2e/run.sh` against a throwaway Odoo with demo data (the
script is the word before the slash). `unit` is a test in
`pan_documents/tests/`. `✗` is not covered, with the reason.

People: **user** (Documents user), **manager** (Documents manager), **plain**
(a colleague without Documents), **elsewhere** (a user of another company),
**portal** (a customer who logs in), **visitor** (nobody).

## Upload

| Id | Who | What | Expected | Covered |
|---|---|---|---|---|
| S01 | user | Upload without choosing a folder | Told to choose one, before picking files | browser, screens |
| S02 | user | Drops a file without choosing a folder | The same message | browser, screens |
| S03 | user | Chooses a folder, uploads two files | Both on the screen | browser, screens |
| S04 | user | The same file again | Numbered, no error | browser, screens |
| S05 | user | Drops three files | All three there | browser, screens |
| S06 | user | One file over the limit, one small | The large one is named with the limit, the small one goes in | browser, screens |
| S07 | user | The connection drops at the second of three | That file is named, the others are in, Odoo is usable | browser, screens |
| S08 | user | Double click on Upload | Asked once, one file | browser, screens |
| S09 | user | Uploads from the list | The same as from the cards | browser, screens |
| U01 | user | Twenty files at once | Twenty files | http, folders |
| U02 | user | `scan.pdf` twice in one upload and once later | `scan.pdf`, `scan(1).pdf`, `scan(2).pdf` | http, folders; unit, names |
| U03-U13 | user | Names: `.env`, no extension, two extensions, emoji, 400 letters, spaces, `.exe`, Hebrew, HTML, `../../etc/passwd` | Goes in under a safe name | http, folders |
| U14 | user | A file of zero bytes | Goes in, downloads empty | http, folders |
| U15 | user | 26 MB with a limit of 25 | Refused, with the limit | http, folders |
| U16 | user | 200 MB | Refused, Odoo stays up | http, folders |
| U17 | user | 24 MB | The same bytes come out | http, folders |
| U18 | user | One refused file between two good ones | The good ones are in | http, folders |
| U19 | plain | Uploads into a folder of Documents | Refused | http, folders |
| U20 | user | Uploads into a folder deleted a moment ago | Refused, no crash | http, folders |
| U21 | user | An extension that is not allowed, in capitals | Refused | http, folders |
| U22 | user | Ten uploads of `photo.jpg` in the same second | Ten files, each with its own name | http, folders |
| X01 | user | A broken PNG, JPG, PDF and SVG | All go in, with an icon | http, folders; unit, names |
| U23 | user | The connection is lost after two of fifteen files | One message with the first ten names and how many more | browser, mistakes |
| U24 | user | Refreshes the page during an upload of twenty | What was in is in, once; the rest was not sent and nothing says so | browser, mistakes |
| U25-U26 | user | Uploads into Customers itself, or makes a folder there or in the folder of a customer | Told in words where files go | browser, mistakes; unit, record_folders |
| X10 | user | Drops a folder from the desktop | Says it was not uploaded | ✗ a browser test cannot drop a real folder |
| X11 | user | A virus | Refused | ✗ Odoo has no scanner |

## Folders and files

| Id | Who | What | Expected | Covered |
|---|---|---|---|---|
| S10 | user | New in a chosen folder | That folder is filled in | browser, screens |
| S11 | user | Saves an empty form | The missing fields are marked | browser, screens |
| S12 | user | New folder inside the chosen one | It is in there | browser, screens |
| S13 | user | New folder without a parent | The parent is marked | browser, screens |
| S14 | user | Archives a file, finds it, restores it | It is back | browser, screens |
| S19 | user | Opens a file and goes back | The folder is still chosen | browser, screens |
| S20 | user | Opens a file someone just deleted | Told so | browser, screens |
| S21 | user | Moves files from the list | They are in the other folder | browser, screens |
| D01-D02 | user | Moves a folder into itself, or into its own subfolder | Refused | http, folders |
| D03 | user | Forty folders deep | Works, the path is right | http, folders |
| D04-D09 | user | Folder names: empty, spaces, slash, 500 letters, HTML, emoji | Made, or refused in plain words | http, folders |
| D10 | user | Two folders with one name | Refused | http, folders |
| D11 | user, manager | Deletes a folder with a subfolder and an archived file in it, or takes it out of the tree as a top folder | A user may do neither. A manager can delete, and folders and file are gone | http, folders; unit, fields |
| D12 | user | Archives and restores by RPC | It is back | http, folders |
| D13 | user | Restores a file next to a newer one of the same name, also one of 255 bytes | It comes back with a number, in 255 bytes | http, folders (a short name); unit, names |
| D14 | user | Copies a file | Same content, another name | http, folders; unit, content |
| D16 | user | Copies a folder with `scan.pdf` and `scan(1).pdf` in it | Both are in the copy | unit, names |
| D17 | user | Copies a folder with forms and a subfolder for a new project | The files and the subfolder keep their names | http, mistakes; unit, names |
| D18 | user | Restores two archived files of one name together | Both back, one with a number | http, mistakes; unit, names |
| D19 | user | Moves thirty files, one name is taken there | Refused, and the name is said; all stay | http, mistakes; unit, names |
| D20 | user, manager | Move one file at the same moment | It is in one of the two folders | http, mistakes |
| D21 | user, manager | Puts the folder of a customer into the one of another | Refused: it would be deleted with the other customer | http, mistakes; unit, record_folders |
| D22 | manager, user | Deletes a folder while the other uploads into it | No file without a folder | http, mistakes |
| D23 | user | Renames a folder in a tab that was open while a manager moved it | Both changes stay | http, mistakes |
| D24 | user | Three thousand files in a folder: rename, move, copy it, next to ten thousand customers | Rename under a second, move six, copy forty | by hand on 2026-12-24 |
| D15 | user | Moves a file next to one of the same name | Refused in words | http, folders |
| K01 | user, manager | One locks, the other changes, archives, deletes | Refused, until it is unlocked | http, folders |
| K02 | manager | Unlocks a file of a colleague who left | Unlocked, when the manager may change the file | browser, mistakes, also on a phone; unit, fields |
| K03 | user | Unlocks a file of a colleague | Refused, no button | browser, mistakes; unit, fields |
| X02 | user | A link `javascript:` | Refused | http, folders |
| X03 | user | Opens a file about a deleted customer | Opens | http, folders |
| X04 | user | Opens a file about a project they cannot see | The name of the project is not shown | http, folders |
| N01 | user | 5000 files in a folder: open, search, tree, upload | Under two seconds each | http, folders |
| N02 | manager | Archives, restores and moves 1200 files in one go | Done | http, folders; unit, names |
| X12 | user | A folder goes to the trash and comes back | | ✗ folders cannot be archived in dms |
| X13 | user | An earlier version of a file | | ✗ not built |
| S23 | user | Opens a file, renames it and saves: text, PDF, picture, no extension | Saved, with the type and size it had | browser, screens; unit, forms (every storage type) |
| S24 | user who only reads | Puts a star on a folder | Starred for themselves only | browser, screens; unit, forms |

## Who sees what

| Id | Who | What | Expected | Covered |
|---|---|---|---|---|
| R | user, plain, elsewhere, portal | Read, search, count, group, export, change, move, copy, share, lock and delete a file in a closed folder, one that is Only for others, one of another company and one of a closed project | Nothing of it, not even the name | http, rights |
| R | the same | The same files by `/web/content`, `/web/image`, portal page, download and chatter address | Closed | http, rights |
| F | the same | Reads and searches a closed folder, opens its page and the folder tree, pulls it into a folder of their own, makes a file or folder in it | Closed | http, rights |
| F2 | user | Names a closed folder in a form, as its place, its top folder or the record it is about, or as the place of a copy | Its path is not shown; as a place or record it is refused | unit, follows |
| F3 | user, manager | Fills in what follows from the folder or the content: storage, path, company of the storage, size, checksum | Refused in words, also in a new file and in an import. Replacing the content goes on | unit, follows and fields |
| F5 | user | Fills in what is for a manager: top folder, groups, address and who may mail there, a lock in another's name, every field not on the list | Refused in words; what the form sends back unchanged is saved | unit, fields and who_decides |
| F6 | plain | Opens a customer | No Documents button | unit, setup |
| F4 | user | Tags beside the files | Only those of files they can open | unit, follows |
| P | visitor, portal | Every address of a file and folder, without a link | Closed | http, rights |
| A01 | salesperson | Files of a colleague's order | Closed | unit, access |
| A02 | portal | Files of their own order and company | Closed | unit, access |
| A03 | user | Adds a group, or moves a folder to widen access | Refused | unit, who_decides |
| A04 | user | Points a file at somebody else's attachment | Refused | unit, file_fields |
| A05 | manager | Only for, on one file | Narrower, never wider | unit, file_fields |
| A06 | user | Adds a file in the Inbox with two companies | The other company does not see it | unit, companies |
| A07 | user | Is taken out of an access group while logged in | Closed that moment | http, mistakes |
| A08 | user | A customer becomes one of another company | Its files close here and open there | http, mistakes |
| A09 | portal | Is in an access group: opens that folder, and another by its address | Only that folder | http, mistakes |
| C15 | user | A project is closed while they work in it | Its files are closed that moment | http, chatter |

## Links

| Id | Who | What | Expected | Covered |
|---|---|---|---|---|
| L01-L09 | visitor | A right, wrong, empty and cut-off link, a file added after sharing, the folder above | Only the right link opens, and only what it is for | http, links |
| L10 | visitor | A shared file is archived | Closed, by its own link and by the folder's | http, links; unit, links |
| L11 | visitor | Downloads an empty file | An empty file | http, links; unit, links |
| L12 | visitor | A file named with HTML, Hebrew and emoji | Shown as text, downloads | http, links |
| L13-L14 | visitor | HTML and SVG with a script | No script runs | http, links |
| L15-L16 | visitor | Reads or writes messages with the link of a file | Refused | http, links; unit, links |
| L17 | user, portal, elsewhere | Opens a link while logged in | Opens | http, links |
| L18 | visitor | Clicks the link in the mail | Lands on the folder | http, links |
| L19 | visitor | The folder was deleted | Opens nothing, no error page | http, links |
| L20 | visitor | A folder of 300 files | Opens | http, links |
| L21-L22 | visitor | Searches and sorts, also with nonsense in the address | Only what the link opens, no error page | http, links |
| L26 | visitor | A closed subfolder, a file Only for, a file of another company in the shared folder | Not named, not opened | unit, links and file_fields |
| L27 | manager | The file or folder closes further: moved, *Only for*, groups, company, also of a folder above or of the storage | The link ends, with a note; a move among equally open folders keeps it, and so does taking a person out of an access group | http, links; unit, links |
| L28 | visitor | A link with a zero byte in it | The page of a wrong link | http, links; unit, links |
| L29 | portal | Downloads a file from an attachment storage | The file | unit, links |
| L23 | manager | Stops sharing and shares again | The old link is closed, there is a new one | http, links; unit, links |
| L24 | visitor | A link with an end date, on the last day and after it | Opens, then closed | http, links; unit, links |
| L25 | user who only reads | Stops sharing | Refused | http, links; unit, links |
| S25 | manager without Access Rights | Makes, opens, edits and saves a storage of each type | Saved; *Linked Models* only shows for who manages access rights | browser, screens; unit, forms |
| S26 | the same | Opens the other screens under Configuration, and a top folder of each storage | No error | browser, screens; unit, forms |
| S22 | manager | Shares a file, reads the link, stops sharing on the form | The button goes, the link is closed | browser, screens |
| L32 | visitor | Opens a link in Dutch and in English | The page is in their language | unit, dutch |
| L33 | manager | Shares a folder with a Dutch and an English contact | Each gets the mail in their own language | unit, dutch |
| L34 | visitor | Opens a shared folder with a web link in it and a file without an extension, also on a phone | Each has an icon, and the last column fits | unit, links; screenshots at 1440 and 390 wide |
| L35 | manager | Copies a shared folder | The copy has no link | http, mistakes |
| L30 | manager | A password on a link | | ✗ not built |
| L31 | visitor | Uploads through a link | | ✗ not built |

## Files of customers, projects and orders

| Id | Who | What | Expected | Covered |
|---|---|---|---|---|
| C01 | user, plain | Three messages with `image.png` | Three files in one folder | http, chatter; unit, names |
| C02-C06 | user | Names with a slash, 300 letters, `..`, HTML | The message is posted, the file has a safe name | http, chatter; unit, names |
| C07 | user | An empty file | Posted | http, chatter |
| C17 | user | A message with a file over the limit, or of a type that is not allowed, next to a small one | Posted with all of them; a note names what is not in Documents | http, chatter; unit, names |
| C08 | plain | Deletes the attachment | Gone from Documents | http, chatter |
| C09 | user | Deletes the file | Gone from the chatter | http, chatter; unit, attachments |
| C10 | portal | Sends `po.pdf` twice on their order | Two files in one folder | http, chatter |
| C11 | portal | Opens Documents on the portal | None of it | http, chatter |
| C12 | user | Presses Documents three times at once | One folder | http, chatter; unit, two_at_once |
| C13 | user | The customer is archived | Folder and files stay | http, chatter |
| C14 | admin | The customer is deleted | The folder goes too | http, chatter; unit, record_folders |
| C16 | user | A customer named with a slash, HTML and emoji | Gets a folder | http, chatter |
| C18 | user | Makes a customer from a quotation, with an address | The folder has the name, not the address | browser, mistakes; unit, record_folders |
| C22 | user | Confirms an order twice at once, and thirty orders together | One folder each | http, mistakes |
| C23 | user | Imports customers, one name twice | A folder each | http, mistakes |
| C24 | user | Moves a file out of the folder of a customer and presses Documents there again | It is there again: the chatter still has the attachment | ✗ known, by hand on 2026-12-24 |
| C25 | user | Renames a file in the folder of a customer | The chatter keeps the old name | ✗ known, by hand on 2026-12-24 |
| S18 | user | Documents on a customer, uploads the same name twice | Two attachments of the customer | browser, screens |
| B03 | user | A technician finishes a signed work order | The report is in the folder of that order under Work Orders, for who can read the order | unit, attachments and access; by hand with `pan_field_service` on 2026-12-24 |
| B04 | user | Replaces the content of a record's file | Written in their name, so the app of the record can refuse it, as Field Service does for a signed report | unit, attachments; by hand with `pan_field_service` on 2026-12-24 |
| B01 | user | Merges two contacts | The files are together | unit, content |
| B02 | user | Moves a file out of the customer's folder, then the customer is deleted | The file stays | unit, content |

## Mail

| Id | Who | What | Expected | Covered |
|---|---|---|---|---|
| E01 | colleague | Two attachments to `documents@` | Two files in the Inbox | unit, mail_in |
| E02 | customer, stranger | Mails to `documents@` | Nothing goes in | unit, mail_in |
| E03 | customer | Answers a mail from a folder | Nothing goes in | unit, mail_in |
| E04 | colleague | Slash in a name, the same name twice, broken picture, empty file | Five files | unit, mail_in |
| E08 | colleague | A file over the limit and one of a type that is not allowed, next to a small one | The small one goes in; a note on the Inbox names the others | unit, mail_in |
| E05 | colleague | The same mail delivered twice | One file | unit, mail_in |
| E06 | colleague | A mail without a file | No file, no error | unit, mail_in |
| E07 | robot | Bounces and automatic answers in a loop | | ✗ Odoo's mail gateway stops these, not tested here |

## Preview and phone

| Id | Who | What | Expected | Covered |
|---|---|---|---|---|
| S15 | user | Opens a preview, presses Esc | Closed, no error | browser, screens |
| S16-S17 | user | Previews HTML and SVG with a script, and opens their address | No script runs | browser, screens |
| M01 | user | On a phone: chooses a folder, uploads a photo by Scan | It is there | browser, screens |
| M02 | user | On a phone: files, file, folders, folder, with a long name | Nothing wider than the screen | browser, screens |
| M03 | user | Preview of Word, Excel, video | | ✗ needs real files and codecs; Odoo's own viewer |

## Installing and removing

| Id | Who | What | Expected | Covered |
|---|---|---|---|---|
| I01 | admin | Installs, with and without Sales, Project and Field Service | Folders and buttons of what is there | unit, setup |
| I02 | admin | Uninstalls and installs again | Closed in between, back after | unit, uninstall; `tools/ci_test.sh` |
| I03 | admin | Uninstalls with links, also of archived files | Every link ends | unit, uninstall |
| I06 | admin | Uninstalls with two companies and an archived file named as a newer one, also with 255 bytes | Every file is kept, the archived one gets a number | unit, uninstall; by hand on the database of the scripts, with thousands of files |
| I04 | admin | Updates from the released version with files, links and customers in it | All still there, links still open | see below |
| I05 | user, plain | Works in Dutch: screens, errors, an upload that is refused | In Dutch, ours and those of dms | unit, dutch |
| I07 | admin | Installs in a Dutch office | Folders, storages and notes in Dutch | unit, dutch |
| I08 | admin | Updates from 1.8.0 with Dutch on, with files and a group of a name of its own | New Dutch; the folders and the group keep their name; the folder of an app installed later is English too | unit, dutch; by hand |
| I09 | user | Works in another language than Dutch | English where dms has none | ✗ Dutch only |
| I10 | admin | Installs or upgrades, looks at the home screen | Documents has our icon of now, also where an older one of ours was; one they chose or uploaded stays | unit, menu_icon |
| I11 | admin | Uninstalls Sales and Project, and installs them again | The folders of the records that are gone go too; new projects and orders get theirs | unit, record_folders; by hand on 2026-12-24 |
| I12 | admin | Updates from 1.9.1 with a customer folder that has an address in its name | The folder gets the name of the customer | by hand on 2026-12-24 |

I04 is run by hand: install the released version, fill it with
`tools/e2e/run.sh chatter`, update, and run every script again.
