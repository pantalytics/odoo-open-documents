// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// Someone in a hurry in the Documents screens, at a desk and on a phone.
const {RUN, check, done, until} = require("./lib.cjs");
const {world, ref} = require("./people.cjs");
const {open} = require("./browser.cjs");

const file = (name, text) => ({name, mimeType: "text/plain", buffer: Buffer.from(text)});

(async () => {
    const w = await world();
    const {admin, sessions: s} = w;
    const contacts = await ref(admin, "base.group_partner_manager");
    await admin.call("res.users", "write", [[w.people.user.id], {group_ids: [[4, contacts]]}]);
    const title = `Desk ${RUN}`;
    const desk = await s.user.create("dms.directory", {name: title, parent_id: w.company});
    const names = async (id = desk) => (await admin.call("dms.file", "search_read", [[["directory_id", "=", id]], ["name"]])).map((f) => f.name).sort();
    const shown = async (ui) => (await ui.page.locator(".o_kanban_record:not(.o_kanban_ghost) .fw-bold").allInnerTexts()).map((x) => x.trim()).sort();

    const ui = await open(w.people.user.login);
    const {page} = ui;
    page.setDefaultTimeout(8000);
    page.on("dialog", (d) => d.accept());
    // What is on the screen, once it is what we expect, or after three seconds.
    const shows = async (view, test) => {
        for (let i = 0; i < 30 && !test(await shown(view)); i++) await view.page.waitForTimeout(100);
        return test(await shown(view)) || (await shown(view));
    };
    const clean = () => {
        const errors = ui.errors.splice(0);
        return errors.length === 0 || errors;
    };
    // The Upload button: the browser asks for files.
    const button = async (files, where = page) => {
        const asked = page.waitForEvent("filechooser", {timeout: 5000});
        await where.locator("button:visible", {hasText: /^\s*(Upload|Scan)\s*$/}).first().click();
        await (await asked).setFiles(files);
        await ui.settle(800);
    };

    await check("S01", "Upload without a folder says what to do, before asking for files", async () => {
        await ui.files();
        await page.locator("button:visible", {hasText: /^\s*Upload\s*$/}).click();
        await page.waitForTimeout(400);
        const said = await ui.said();
        return /Choose a folder first/.test(said) || said;
    });
    await check("S02", "dropping files without a folder says the same", async () => {
        await ui.files();
        await ui.drop([{name: "lost.txt", text: "x"}]);
        const said = await ui.said();
        return /Choose a folder first/.test(said) || said;
    });
    await check("S03", "choose a folder, upload two files: they are on the screen", async () => {
        await ui.files();
        await ui.choose("Company", title);
        await button([file("one.txt", "1"), file("two.txt", "2")]);
        const got = await shows(ui, (names) => names.join() === "one.txt,two.txt");
        return got === true ? clean() : got;
    });
    await check("S04", "the same file again asks; Keep Both numbers it, no error", async () => {
        await button([file("one.txt", "again")]);
        await page.locator(".modal button", {hasText: "Keep Both"}).click();
        await ui.settle(800);
        const got = await shows(ui, (names) => names.join() === "one(1).txt,one.txt,two.txt");
        return (got === true && !(await ui.said())) || [got, await ui.said()];
    });
    await check("S05", "dropping three files at once", async () => {
        await ui.drop(["d1", "d2", "d3"].map((name) => ({name: `${name}.txt`, text: name})));
        return shows(ui, (names) => names.filter((n) => n.startsWith("d")).length === 3);
    });
    await check("S06", "a file that is too large is named, the other one goes in", async () => {
        await button([{name: "film.mov", mimeType: "video/quicktime", buffer: Buffer.alloc(27e6, 1)}, file("small.txt", "x")]);
        const said = await ui.said();
        await ui.shot("S06");
        return (/film\.mov/.test(said) && /25 MB/.test(said) && (await names()).includes("small.txt")) || said;
    });
    await check("S07", "the connection drops during an upload: told which file, Odoo usable after", async () => {
        await ui.files();
        await ui.choose("Company", title);
        let n = 0;
        await page.route("**/web/binary/upload_dms_file", (route) => (n++ === 1 ? route.abort("connectionreset") : route.continue()));
        await button([file("net1.txt", "1"), file("net2.txt", "2"), file("net3.txt", "3")]);
        await page.unroute("**/web/binary/upload_dms_file");
        const said = await ui.said();
        const got = await names();
        const usable = (await page.locator(".o_blockUI").count()) === 0;
        ui.errors.splice(0);
        return (/net2\.txt/.test(said) && /Not uploaded/.test(said) && got.includes("net1.txt") && got.includes("net3.txt") && !got.includes("net2.txt") && usable) || [said, got, usable];
    });
    await check("S08", "Upload clicked twice asks once, and one file goes in once", async () => {
        await ui.files();
        await ui.choose("Company", title);
        const asked = page.waitForEvent("filechooser");
        await page.locator("button:visible", {hasText: /^\s*Upload\s*$/}).dblclick();
        await (await asked).setFiles([file("double.txt", "x")]);
        await ui.settle(800);
        return (await names()).filter((n) => n.startsWith("double")).length === 1 || (await names());
    });
    await check("S09", "from the list: Upload works too", async () => {
        await page.locator(".o_switch_view.o_list").click();
        await ui.settle();
        await button([file("list.txt", "x")]);
        return ((await names()).includes("list.txt") && (await page.locator(".o_data_row", {hasText: "list.txt"}).count()) === 1) || (await ui.said());
    });
    await check("S10", "New in a folder has that folder filled in", async () => {
        await ui.files();
        await ui.choose("Company", title);
        await page.locator(".o-kanban-button-new").first().click();
        await ui.settle();
        const value = await page.locator(".o_field_widget[name=directory_id] input").inputValue();
        return value.includes(title) || value;
    });
    await check("S11", "saving an empty file form points at what is missing", async () => {
        await page.locator(".o_form_button_save").click();
        await page.waitForTimeout(400);
        const wrong = await page.locator(".o_field_invalid").count();
        await page.locator(".o_form_button_cancel").click();
        await ui.settle();
        return wrong > 0 || wrong;
    });
    await check("S12", "a new folder inside the chosen one", async () => {
        await ui.folders();
        await ui.choose("Company", title);
        await page.locator(".o-kanban-button-new").first().click();
        await ui.settle();
        const parent = await page.locator(".o_field_widget[name=parent_id] input").inputValue();
        await page.locator(".o_field_widget[name=name] input").first().fill("Letters");
        await page.locator(".o_form_button_save").click();
        await ui.settle();
        const n = await admin.call("dms.directory", "search_count", [[["name", "=", "Letters"], ["parent_id", "=", desk]]]);
        return (parent.includes(title) && n === 1 && clean()) || [parent, n, await ui.said()];
    });
    await check("S13", "a new folder without a parent says what is missing", async () => {
        await ui.folders();
        await page.locator(".o-kanban-button-new").first().click();
        await ui.settle();
        await page.locator(".o_field_widget[name=name] input").first().fill("Nowhere");
        await page.locator(".o_form_button_save").click();
        await ui.settle();
        const said = await ui.said();
        await ui.shot("S13");
        const marked = await page.locator(".o_field_invalid[name=parent_id]").count();
        await page.locator(".modal button", {hasText: /Close|Discard|Ok/}).first().click().catch(() => {});
        await page.locator(".o_form_button_cancel").click().catch(() => {});
        await ui.settle();
        return marked === 1 || /parent directory/i.test(said) || said;
    });
    await check("S14", "archive a file from its card, find it, restore it", async () => {
        await ui.files();
        await ui.choose("Company", title);
        const card = page.locator(".o_kanban_record", {hasText: "two.txt"});
        await card.hover();
        await card.locator(".o_dropdown_kanban button, button.o-dropdown").first().click();
        await page.locator(".o-dropdown--menu a", {hasText: "Archive"}).click();
        await ui.settle();
        const away = await until(async () => !(await names()).includes("two.txt"));
        await page.locator(".o_searchview_dropdown_toggler").click();
        await page.locator(".o_filter_menu .o_menu_item", {hasText: "Archived Files"}).click();
        await page.keyboard.press("Escape");
        await ui.settle();
        const there = (await shown(ui)).join();
        await card.hover();
        await card.locator(".o_dropdown_kanban button, button.o-dropdown").first().click();
        await page.locator(".o-dropdown--menu a", {hasText: "Unarchive"}).click();
        await ui.settle();
        const back = await until(async () => (await names()).includes("two.txt"));
        return (away && there === "two.txt" && back && clean()) || [away, there, back];
    });
    await check("S15", "the preview opens and Esc closes it", async () => {
        await ui.files();
        await ui.choose("Company", title);
        await page.locator(".o_kanban_dms_file_preview").first().click();
        await page.waitForSelector(".o-FileViewer");
        await page.keyboard.press("Escape");
        await page.waitForTimeout(400);
        return (await page.locator(".o-FileViewer").count()) === 0 && clean();
    });
    for (const [id, name, text] of [["S16", "evil.html", "<script>top.pwned=1;window.pwned=1</script>"], ["S17", "evil.svg", "<svg xmlns='http://www.w3.org/2000/svg' onload='top.pwned=1'><script>top.pwned=1</script></svg>"]]) {
        await check(id, `a script in ${name} does not run in the preview or by its address`, async () => {
            const one = await w.file(s.user, desk, name, text);
            await ui.files();
            await ui.choose("Company", title);
            await page.locator(".o_kanban_record", {hasText: name}).locator(".o_kanban_dms_file_preview").click();
            await ui.settle(800);
            const inside = await page.evaluate(() => window.pwned);
            const tab = await ui.context.newPage();
            await tab.goto(`${process.env.BASE || "http://127.0.0.1:8123"}/web/content/dms.file/${one}/content`).catch(() => {});
            const outside = await tab.evaluate(() => window.pwned).catch(() => undefined);
            await tab.close();
            ui.errors.splice(0);
            return (!inside && !outside) || [inside, outside];
        });
    }
    const customer = await admin.create("res.partner", {name: `Shop ${RUN}`, is_company: true});
    await check("S18", "Documents on a customer, upload there: it is an attachment of the customer", async () => {
        await ui.go(`contacts/${customer}`);
        const more = page.locator(".o-form-buttonbox .o_button_more");
        const documents = page.locator("button[name=action_pan_documents]:visible");
        // The form comes in later than its address; then the button is there or under More.
        await documents.or(more).first().waitFor();
        if (!(await documents.count())) await more.click();
        await documents.click();
        await ui.settle(800);
        await button([file("offer.txt", "x"), file("offer.txt", "y")]);
        await ui.shot("S18");
        const got = async () => (await admin.call("ir.attachment", "search_read", [[["res_model", "=", "res.partner"], ["res_id", "=", customer]], ["name"]])).map((x) => x.name).sort().join();
        return ((await until(async () => (await got()) === "offer(1).txt,offer.txt")) && clean()) || [await got(), await ui.said()];
    });
    await check("S19", "back after opening a file keeps the folder", async () => {
        await ui.files();
        await ui.choose("Company", title);
        await page.locator(".o_kanban_record .fw-bold").first().click();
        await ui.settle();
        await page.goBack();
        await ui.settle(800);
        const active = await page.locator(".o_search_panel_category_value .active .o_search_panel_label_title").allInnerTexts();
        return active.join().includes(title) || active;
    });
    await check("S20", "a file another person deleted: opening it says so", async () => {
        const id = await w.file(admin, desk, "aaa-gone.txt", "x", {pan_company_id: false});
        await ui.files();
        await ui.choose("Company", title);
        await admin.call("dms.file", "unlink", [[id]]);
        await page.locator(".o_kanban_record", {hasText: "aaa-gone.txt"}).locator(".fw-bold").click();
        await ui.settle(800);
        const said = await ui.said();
        ui.errors.splice(0);
        return /deleted|not exist|no longer/i.test(said) || said;
    });
    await check("S21", "move files from the list to another folder", async () => {
        const to = await s.user.create("dms.directory", {name: `Other ${RUN}`, parent_id: w.company});
        await ui.files();
        await ui.choose("Company", title);
        await page.locator(".o_switch_view.o_list").click();
        await ui.settle();
        await page.locator(".o_data_row", {hasText: "d1.txt"}).locator("input[type=checkbox]").click();
        await page.locator(".o_cp_action_menus .dropdown-toggle, .o_control_panel button", {hasText: /^\s*Actions\s*$/}).first().click();
        await page.locator(".o-dropdown--menu .o_menu_item, .o-dropdown--menu .dropdown-item", {hasText: /^\s*Move\s*$/}).click();
        await page.waitForSelector(".modal");
        await page.locator(".modal .o_field_widget[name=directory_id] input").fill(`Other ${RUN}`);
        await page.locator(".o-autocomplete--dropdown-item", {hasText: `Other ${RUN}`}).first().click();
        await page.locator(".modal button[name=process]").click();
        await page.locator(".modal button.btn-primary", {hasText: /Ok/i}).last().click().catch(() => {});
        await ui.settle(800);
        return (await until(async () => (await names(to)).join() === "d1.txt")) || (await ui.said());
    });
    await check("S23", "open a file, rename it and save: of every kind", async () => {
        const wrong = [];
        const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==", "base64");
        const kinds = {txt: "plan ".repeat(400), pdf: `%PDF-1.4 ${"x".repeat(2000)}`, png, "": "no extension ".repeat(200)};
        for (const [kind, content] of Object.entries(kinds)) {
            const end = kind && `.${kind}`;
            const id = await s.user.create("dms.file", {name: `before${end}`, directory_id: desk, content: Buffer.from(content).toString("base64")});
            await ui.go(`action-dms.action_dms_file/${id}`);
            await page.locator(".o_field_widget[name=name] input").first().fill(`after${end}`);
            await page.locator(".o_form_button_save").click();
            await ui.settle();
            const [row] = await admin.call("dms.file", "read", [[id], ["name", "size"]]);
            const errors = clean();
            if (row.name !== `after${end}` || row.size !== Buffer.from(content).length || errors !== true || (await ui.said())) wrong.push([kind, row, errors, await ui.said()]);
        }
        return wrong.length === 0 || wrong;
    });
    await check("S24", "a star on a folder one may only read", async () => {
        const group = await admin.create("dms.access.group", {name: `Readers ${RUN}`, explicit_user_ids: [[6, 0, [w.people.user.id]]]});
        const [managers] = await admin.call("dms.access.group", "search", [[["pan_role", "=", "manager"]]]);
        const id = await admin.create("dms.directory", {name: `Rules ${RUN}`, parent_id: w.company, inherit_group_ids: false, group_ids: [[6, 0, [group, managers]]], pan_company_id: false});
        await ui.folders();
        await ui.choose("Company");
        await page.locator(".o_kanban_record", {hasText: `Rules ${RUN}`}).locator("[name=toggle_starred]").click();
        await ui.settle();
        const starred = async () => (await s.user.call("dms.directory", "read", [[id], ["starred"]]))[0].starred;
        return ((await until(starred)) && clean() && !(await ui.said())) || (await ui.said());
    });
    await ui.browser.close();

    // A manager shares and stops sharing.
    const boss = await open(w.people.manager.login);
    boss.page.setDefaultTimeout(8000);
    await check("S22", "share a file, end the link on its form", async () => {
        const id = await w.file(s.user, desk, "shared.txt", "x");
        await boss.go(`action-dms.action_dms_file/${id}`);
        await boss.page.locator(".o_cp_action_menus button").first().click();
        await boss.page.locator(".o-dropdown--menu .dropdown-item, .o-dropdown--menu .o_menu_item", {hasText: /^\s*Share\s*$/}).click();
        await boss.page.waitForSelector(".modal .o_field_widget[name=link_access]");
        const access = boss.page.locator(".modal .o_field_widget[name=link_access]");
        if (await access.locator("select").count()) {
            await access.locator("select").selectOption({label: "Viewer"});
        } else {
            await access.locator("input").click();
            await boss.page.locator(".o_select_menu_item", {hasText: "Viewer"}).first().click();
        }
        await boss.page.locator(".modal footer button:visible", {hasText: /^\s*Save\s*$/}).click();
        await boss.page.waitForSelector(".modal .o_field_widget[name=share_link]");
        await boss.shot("S22a");
        await boss.page.keyboard.press("Escape");
        await boss.settle();
        await boss.page.reload();
        await boss.settle(800);
        await boss.shot("S22b");
        await boss.page.locator("button[name=action_pan_stop_sharing]").click();
        await boss.page.locator(".modal .btn-primary").click();
        await boss.settle();
        const [row] = await admin.call("dms.file", "read", [[id], ["access_token"]]);
        return (row.access_token === false && (await boss.page.locator("button[name=action_pan_stop_sharing]").count()) === 0) || row;
    });
    await check("S25", "a manager without Access Rights opens, makes and edits every storage type", async () => {
        const wrong = [];
        const see = async (what) => {
            const said = await boss.said();
            const errors = boss.errors.splice(0);
            if (said || errors.length) wrong.push([what, said, errors]);
        };
        const make = async (type, name) => {
            await boss.page.locator(".o_field_widget[name=name] input").first().fill(name);
            const field = boss.page.locator(".o_field_widget[name=save_type]");
            if (type && (await field.locator("select").count())) {
                await field.locator("select").selectOption({label: type});
            } else if (type) {
                await field.locator("input").click();
                await boss.page.locator(".o_select_menu_item", {hasText: type}).first().click();
            }
            await boss.page.locator(".o_form_button_save").click();
            await boss.settle();
        };
        for (const type of ["Database", "Filestore", "Attachment"]) {
            await boss.go("action-dms.action_dms_storage/new");
            const name = `${type} ${RUN}`;
            await make(type, name);
            await see(`new ${type}`);
            const [id] = await admin.call("dms.storage", "search", [[["name", "=", name]]]);
            if (!id) {
                wrong.push(`${type} not saved`);
                continue;
            }
            await boss.go(`action-dms.action_dms_storage/${id}`);
            await make(null, `${name} b`);
            await see(`edit ${type}`);
            const [row] = await admin.call("dms.storage", "read", [[id], ["name", "save_type"]]);
            if (row.name !== `${name} b` || row.save_type !== {Database: "database", Filestore: "file", Attachment: "attachment"}[type]) wrong.push(row);
        }
        for (const id of await admin.call("dms.storage", "search", [[]])) {
            await boss.go(`action-dms.action_dms_storage/${id}`);
            await see(`storage ${id}`);
        }
        await boss.shot("S25");
        return wrong.length === 0 || wrong;
    });
    await check("S26", "a manager opens every other screen under Configuration, and a folder of each storage", async () => {
        const wrong = [];
        const look = async (path) => {
            await boss.go(path);
            const said = await boss.said();
            const errors = boss.errors.splice(0);
            if (said || errors.length) wrong.push([path, said, errors]);
        };
        for (const [action, model] of [["tag", "dms.tag"], ["category", "dms.category"], ["access_groups", "dms.access.group"], ["directory", "dms.directory"]]) {
            const path = `action-dms.action_dms_${action}`;
            await look(path);
            await look(`${path}/new`);
            await boss.page.locator(".o_form_button_cancel").click({timeout: 1000}).catch(() => {});
            const domain = model === "dms.directory" ? [["is_root_directory", "=", true]] : [];
            const ids = await s.manager.call(model, "search", [domain], {limit: 4});
            for (const id of ids) await look(`${path}/${id}`);
        }
        await look("action-dms.action_dms_file_migration");
        return wrong.length === 0 || wrong;
    });
    await boss.browser.close();

    // On a phone.
    const phone = await open(w.people.user.login, {phone: true});
    phone.page.setDefaultTimeout(8000);
    // Without folders in it: Odoo keeps the list of folders open on one that has them.
    const bag = `Phone ${RUN}`;
    const bagId = await s.user.create("dms.directory", {name: bag, parent_id: w.company});
    await check("M01", "phone: choose a folder and upload a photo", async () => {
        await phone.files();
        await phone.page.locator(".o_search_panel .dropdown-toggle, .o_search_panel button").first().click();
        await phone.page.waitForTimeout(400);
        await phone.shot("M01a");
        const label = (name) => phone.page.locator(`.o_search_panel_label_title:text-is("${name}")`);
        if (!(await label(bag).isVisible())) {
            await phone.page.locator(".o_search_panel_category_value > header", {has: label("Company")}).locator(".o_toggle_fold").click();
        }
        await label(bag).click();
        await phone.settle();
        if (!(await phone.page.locator("button:visible", {hasText: /^\s*Scan\s*$/}).count())) {
            await phone.page.locator("button:visible:has(.oi-ellipsis-v, .fa-ellipsis-v)").first().click();
        }
        const asked = phone.page.waitForEvent("filechooser");
        await phone.page.locator("button:visible", {hasText: /^\s*(Scan|Upload)\s*$/}).first().click();
        await (await asked).setFiles([file("image.jpg", "x")]);
        await phone.settle(800);
        await phone.shot("M01");
        return (await until(async () => (await names(bagId)).includes("image.jpg"))) || (await phone.said());
    });
    await check("M02", "phone: nothing on the file and folder screens is wider than the screen", async () => {
        const wide = [];
        const id = await w.file(s.user, desk, `${"verylongname".repeat(12)}.txt`, "x");
        for (const path of ["action-dms.action_dms_file", `action-dms.action_dms_file/${id}`, "action-dms.action_dms_directory", `action-dms.action_dms_directory/${desk}`]) {
            await phone.go(path);
            const by = await phone.page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
            if (by > 1) wide.push([path, by]);
        }
        return wide.length === 0 || wide;
    });
    await phone.browser.close();
    done("screens");
})();
