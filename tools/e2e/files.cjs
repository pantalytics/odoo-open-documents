// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// Trash, versions, sections, shortcuts and preview, at a desk and on a phone.
const fs = require("fs");
const {RUN, check, done, until} = require("./lib.cjs");
const {world} = require("./people.cjs");
const {open} = require("./browser.cjs");

(async () => {
    const w = await world();
    const {admin, sessions: s} = w;
    const boss = w.people.manager.login;
    const title = `Files ${RUN}`;
    const other = `Second ${RUN}`;
    const desk = await s.user.create("dms.directory", {name: title, parent_id: w.company});
    const there = await s.user.create("dms.directory", {name: other, parent_id: w.company});
    for (const name of ["alpha.txt", "beta.txt", "sheet.xlsx"]) {
        await w.file(admin, desk, name, `text of ${name}`, {pan_company_id: false});
    }
    // Told by its first bytes: a zip.
    const zip = Buffer.from("504b0506000000000000000000000000000000000000", "hex").toString("base64");
    const [sheet] = await admin.call("dms.file", "search", [[["directory_id", "=", desk], ["name", "=", "sheet.xlsx"]]]);
    await admin.call("dms.file", "write", [[sheet], {content: zip}]);
    if (process.env.MEDIA) {
        for (const name of fs.readdirSync(process.env.MEDIA)) {
            const content = fs.readFileSync(`${process.env.MEDIA}/${name}`).toString("base64");
            await admin.create("dms.file", {name, directory_id: desk, content, pan_company_id: false});
        }
    }
    const read = (domain, fields) => admin.call("dms.file", "search_read", [domain, fields], {context: {active_test: false}});

    // Only one of the two: WAY=F or WAY=P.
    const ways = [
        ["F", {}, "at a desk"],
        ["P", {phone: true}, "on a phone"],
    ].filter(([id]) => !process.env.WAY || process.env.WAY === id);
    for (const [id, options, where] of ways) {
        const ui = await open(boss, options);
        const {page} = ui;
        page.setDefaultTimeout(8000);
        const {phone} = options;
        const cards = async () => (await page.locator(".o_kanban_record:not(.o_kanban_ghost) .fw-bold").allInnerTexts()).map((x) => x.trim()).sort();
        const shows = async (name, wanted = true) => (await until(async () => (await cards()).includes(name) === wanted)) || (await cards()).join();
        // The sheet at the bottom of a phone slides away.
        const shut = async () => {
            const sheet = page.locator(".o_bottom_sheet_backdrop, .o_bottom_sheet_dismiss");
            await ui.settle(1000);
            if (await sheet.count()) {
                await page.mouse.click(200, 100);
            }
            await until(async () => !(await sheet.count()));
            await ui.settle(500);
        };
        const tree = async (...names) => {
            if (!phone) {
                return ui.choose(...names);
            }
            await page.locator(".o_search_panel .o-dropdown-caret").first().click();
            await ui.settle(300);
            const label = (name) => page.locator(`.o_search_panel_label_title:text-is("${name}")`);
            const last = label(names.at(-1));
            if (!(await last.isVisible())) {
                await page.locator(".o_search_panel_category_value > header", {has: label(names[0])}).locator(".o_toggle_fold").click();
            }
            await last.click();
            await ui.settle(300);
            await shut(); // it stays open on a folder with folders
        };
        const folder = async (name) => {
            await ui.files();
            await tree("Company", name);
        };
        const section = async (name) => {
            if (phone) {
                await page.locator(".o_pan_section", {hasText: name}).click();
            } else {
                await ui.choose(name);
            }
            await ui.settle();
        };
        const card = (name) => page.locator(".o_kanban_record", {hasText: name}).first();
        const menu = async (name, action) => {
            await card(name).hover();
            await card(name).locator(".o_dropdown_kanban button, button.o-dropdown").first().click();
            await ui.settle(1000); // a click while the sheet slides in closes it
            await ui.shot(`${id}-menu`);
            await page.locator(".o-dropdown--menu a", {hasText: action}).click();
            await ui.settle();
        };

        await check(`${id}01`, `move a file to the trash and restore it ${where}`, async () => {
            await folder(title);
            await menu("alpha.txt", "Move to Trash");
            const gone = await shows("alpha.txt", false);
            await ui.files();
            await section("Trash");
            const inTrash = await shows("alpha.txt");
            await ui.shot(`${id}01-trash`);
            await menu("alpha.txt", "Restore");
            const left = await shows("alpha.txt", false);
            await folder(title);
            const back = await shows("alpha.txt");
            return [gone, inTrash, left, back].every((x) => x === true) || [gone, inTrash, left, back];
        });
        await check(`${id}02`, `a star ${where}`, async () => {
            await folder(title);
            await card("beta.txt").locator(".o_favorite button, .o_favorite a, .o_favorite i").first().click();
            await ui.settle();
            await ui.files();
            await section("Starred");
            const ok = await shows("beta.txt");
            await ui.shot(`${id}02-starred`);
            await card("beta.txt").locator(".o_favorite button, .o_favorite a, .o_favorite i").first().click();
            await ui.settle();
            return ok;
        });
        await check(`${id}03`, `a text is previewed, a sheet offers a download ${where}`, async () => {
            await folder(title);
            await card("alpha.txt").locator(".o_kanban_dms_file_preview").click();
            await page.waitForSelector(".o-FileViewer");
            await ui.settle();
            await ui.shot(`${id}03-text`);
            await page.locator(".o-FileViewer [title='Close'], .o-FileViewer [aria-label='Close'], .o-FileViewer-headerButton .fa-times, .o-FileViewer .oi-close").last().click();
            await ui.settle();
            await card("sheet.xlsx").locator(".o_kanban_dms_file_preview").click();
            await ui.settle();
            await ui.shot(`${id}03-sheet`);
            const said = await ui.said();
            return /No preview/.test(said) && /Download/.test(said) ? true : said;
        });
        await check(`${id}04`, `Recent has the file that was opened ${where}`, async () => {
            await ui.files();
            await section("Recent");
            await ui.shot(`${id}04-recent`);
            return shows("alpha.txt");
        });
        await check(`${id}05`, `upload the same name as a new version, and restore the old one ${where}`, async () => {
            await folder(title);
            if (phone && !(await page.locator("button:visible", {hasText: /^\s*(Upload|Scan)\s*$/}).count())) {
                await page.locator("button:visible:has(.oi-ellipsis-v, .fa-ellipsis-v)").first().click();
                await ui.settle();
            }
            const asked = page.waitForEvent("filechooser", {timeout: 5000});
            asked.catch(() => {});
            await page.locator("button:visible, .o-dropdown--menu :visible", {hasText: /^\s*(Upload|Scan)\s*$/}).first().click();
            const text = `new ${id}`;
            await (await asked).setFiles([{name: "beta.txt", mimeType: "text/plain", buffer: Buffer.from(text)}]);
            await page.waitForSelector(".modal");
            await ui.shot(`${id}05-ask`);
            await page.locator(".modal button", {hasText: "New Version"}).click();
            await ui.settle(800);
            await shut();
            const count = async () => (await read([["directory_id", "=", desk], ["name", "like", "beta"]], ["name", "content", "pan_version_count"]))[0];
            const one = await count();
            await menu("beta.txt", "Versions");
            await page.waitForSelector(".modal");
            await ui.shot(`${id}05-versions`);
            await page.locator(".modal button[name=action_pan_restore]").first().click();
            await ui.settle(800);
            const two = await count();
            await page.locator(".modal .modal-footer button:visible, .modal .btn-close").last().click().catch(() => {});
            const right = Buffer.from(one.content, "base64").toString() === text && Buffer.from(two.content, "base64").toString() !== text;
            return (right && two.pan_version_count === one.pan_version_count) || [one, two];
        });
        await check(`${id}06`, `a shortcut in another folder opens the file ${where}`, async () => {
            await folder(title);
            await menu("beta.txt", "Create Shortcut");
            await page.waitForSelector(".modal");
            const field = page.locator(".modal .o_field_widget[name=directory_id]");
            if (phone) {
                await field.click();
                await page.locator(".modal .o_kanban_record, .modal .o_data_row", {hasText: other}).first().click();
            } else {
                await field.locator("input").fill(other);
                await page.locator(".o-autocomplete--dropdown-item", {hasText: other}).last().click();
            }
            await ui.settle();
            await ui.shot(`${id}06-choose`);
            await page.locator(".modal button[name=process]:visible").click();
            await ui.settle(800);
            await folder(other);
            await ui.shot(`${id}06-shortcut`);
            await card("beta").locator(".fw-bold").click();
            await ui.settle(800);
            const [file] = await read([["directory_id", "=", desk], ["name", "=", "beta.txt"]], ["id"]);
            await ui.shot(`${id}06-original`);
            return page.url().includes(String(file.id)) || page.url();
        });
        await check(`${id}07`, `rename from the card ${where}`, async () => {
            await folder(title);
            await menu("sheet.xlsx", "Rename");
            await page.locator(".modal .o_field_widget[name=name] input").fill(`sheet ${id}.xlsx`);
            await ui.shot(`${id}07-rename`);
            await page.locator(".modal .o_form_button_save, .modal button.btn-primary").first().click();
            await ui.settle(800);
            const ok = await shows(`sheet ${id}.xlsx`);
            await admin.call("dms.file", "write", [(await read([["directory_id", "=", desk], ["name", "=", `sheet ${id}.xlsx`]], ["id"])).map((f) => f.id), {name: "sheet.xlsx"}]);
            return ok;
        });
        await check(`${id}08`, `upload in My Drive makes the folder ${where}`, async () => {
            await ui.files();
            await section("My Drive");
            await ui.drop([{name: `mine ${id}.txt`, text: "x"}]);
            const ok = await shows(`mine ${id}.txt`);
            await ui.shot(`${id}08-mine`);
            const drives = await s.manager.call("dms.directory", "search_count", [[["pan_personal_user_id.login", "=", boss]]]);
            return (ok === true && drives === 1) || [ok, drives, await ui.said()];
        });
        await check(`${id}09`, `a folder to the trash and back ${where}`, async () => {
            await ui.folders();
            await tree("Company");
            await menu(other, "Move to Trash");
            const gone = await shows(other, false);
            await ui.folders();
            await section("Trash");
            const inTrash = await shows(other);
            await ui.shot(`${id}09-folders`);
            await menu(other, "Restore");
            const [one] = await admin.call("dms.directory", "read", [[there], ["active"]]);
            return (gone === true && inTrash === true && one.active) || [gone, inTrash, one];
        });
        await check(`${id}10`, `Delete in the form is the trash; the details are there ${where}`, async () => {
            await folder(title);
            await menu("alpha.txt", "Open");
            await ui.shot(`${id}10-form`);
            await page.locator(".o_cp_action_menus button, .o_control_panel button .fa-cog").first().click();
            await ui.settle();
            await ui.shot(`${id}10-actions`);
            await page.locator(".o-dropdown--menu .o_menu_item, .o-dropdown--menu .dropdown-item", {hasText: "Move to Trash"}).click();
            await ui.settle(800);
            const [one] = await read([["directory_id", "=", desk], ["name", "=", "alpha.txt"]], ["id", "active"]);
            await admin.call("dms.file", "action_pan_restore", [[one.id]]);
            return !one.active || one;
        });
        if (process.env.MEDIA) {
            await check(`${id}11`, `film, sound, picture and PDF play in the viewer ${where}`, async () => {
                const wrong = [];
                for (const name of fs.readdirSync(process.env.MEDIA)) {
                    await folder(title);
                    await card(name).locator(".o_kanban_dms_file_preview").click();
                    await page.waitForSelector(".o-FileViewer").catch(() => wrong.push(name));
                    await ui.settle(800);
                    await ui.shot(`${id}11-${name}`);
                    const film = page.locator(".o-FileViewer video");
                    if (await film.count()) {
                        const got = await film.evaluate((v) => [v.readyState, v.error && v.error.message, v.currentSrc]);
                        if (got[0] < 1) wrong.push([name, ...got]);
                    }
                }
                return !wrong.length || wrong;
            });
        }
        await check(`${id}12`, `no script error ${where}`, async () => !ui.errors.length || ui.errors);
        await ui.browser.close();
    }
    done("files");
})();
