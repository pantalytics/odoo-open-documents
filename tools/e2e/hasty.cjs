// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// Actions from the menu of a small screen, two clicks, two windows at once, and a
// name typed while the pages of a PDF still come in.
const {RUN, Session, check, done, until} = require("./lib.cjs");
const {user, world} = require("./people.cjs");
const {open} = require("./browser.cjs");

// A PDF with this many full pages.
function pdf(pages) {
    const line = (i) => `1 0 0 1 20 ${800 - (i % 50) * 15} Tm (text ${i} on a page) Tj`;
    const text = `BT /F1 9 Tf ${Array.from({length: 400}, (_, i) => line(i)).join(" ")} ET`;
    const kids = Array.from({length: pages}, (_, i) => `${5 + i} 0 R`).join(" ");
    const objects = [
        "<</Type/Catalog/Pages 2 0 R>>",
        `<</Type/Pages/Count ${pages}/Kids[${kids}]>>`,
        "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
        `<</Length ${text.length}>>stream\n${text}\nendstream`,
        ...Array.from({length: pages}, () =>
            "<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 3 0 R>>>>>>"
        ),
    ];
    let out = "%PDF-1.4\n";
    const at = objects.map((body, i) => {
        const offset = out.length;
        out += `${i + 1} 0 obj${body}endobj\n`;
        return offset;
    });
    const start = out.length;
    out += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
    out += at.map((offset) => `${String(offset).padStart(10, "0")} 00000 n \n`).join("");
    out += `trailer<</Size ${objects.length + 1}/Root 1 0 R>>\nstartxref\n${start}\n%%EOF`;
    return Buffer.from(out, "latin1").toString("base64");
}

(async () => {
    const w = await world();
    const {admin, sessions: s} = w;
    const lines = await admin.call("pan.documents.action", "search_read", [[], ["name"]]);
    const line = (name) => lines.find((one) => one.name === name)?.id;
    const wanted = ["Create Vendor Bill", "Create Task", "Move", "Create Shortcut"].filter(line);
    const folder = await admin.create("dms.directory", {
        name: `Hasty ${RUN}`,
        parent_id: w.company,
        pan_action_ids: [[6, 0, wanted.map(line)]],
    });
    const groups = ["base.group_user", "dms.group_dms_manager", "project.group_project_user"];
    if (line("Create Vendor Bill")) groups.push("account.group_account_invoice");
    const clerk = (await user(admin, "clerk", groups)).login;
    let number = 0;
    const file = (pages = 1) =>
        admin.create("dms.file", {name: `h${number++}.pdf`, directory_id: folder, content: pdf(pages), pan_company_id: false});
    const bills = () => admin.call("account.move", "search_count", [[["move_type", "=", "in_invoice"]]]);
    // A task without a project is for who made it.
    const own = await new Session().login(clerk);
    const tasks = () => own.call("project.task", "search_count", [[]]);

    for (const width of (process.env.WIDE || "390 700 1440").split(" ").map(Number)) {
        const ui = await open(clerk, {width, phone: width === 390});
        const {page} = ui;
        page.setDefaultTimeout(8000);
        const form = async (id) => {
            await ui.go(`dms.file/${id}`);
            if (width < 768) {
                await page.locator(".o_statusbar_buttons button").last().click();
                await ui.settle(1000);
            }
        };
        const button = async (name) => {
            const direct = page.locator(".o_pan_file_actions > button", {hasText: name});
            if (await direct.count()) {
                return direct.first();
            }
            await page.locator(".o_pan_file_actions button:has(.fa-bolt)").click();
            await ui.settle(1000);
            return page.locator(".o-dropdown-item", {hasText: name}).last();
        };
        for (const name of wanted) {
            await check(`H${width}`, `${name} from the form, ${width} wide`, async () => {
                const before = name === "Create Vendor Bill" && (await bills());
                await form(await file());
                await (await button(name)).click();
                if (name === "Create Vendor Bill") {
                    const there = await until(() => /account\.move|bill/i.test(page.url()));
                    return (there && (await bills()) === before + 1) || page.url();
                }
                await page.waitForSelector(".modal");
                await ui.settle();
                await ui.shot(`H${width}-${name}`);
                const title = await page.locator(".modal").innerText();
                return title.includes(name) || title;
            });
        }
        await check(`H${width}`, `Download as Zip from the form, ${width} wide`, async () => {
            await form(await file());
            const download = page.waitForEvent("download");
            download.catch(() => {});
            await (await button("Download as Zip")).click();
            return /\.zip$/.test((await download).suggestedFilename()) || "no zip";
        });
        await check(`H${width}`, `a card in the trash can be restored or deleted, ${width} wide`, async () => {
            const id = await file();
            await admin.call("dms.file", "action_pan_trash", [[id]]);
            await ui.files();
            if (width < 768) {
                await page.locator(".o_pan_section", {hasText: "Trash"}).click();
            } else {
                await ui.choose("Trash");
            }
            await ui.settle();
            const card = page.locator(".o_kanban_record", {hasText: `h${number - 1}.pdf`}).first();
            await card.hover();
            await card.locator(".o_dropdown_kanban button, button.o-dropdown").first().click();
            await ui.settle(1000);
            await ui.shot(`H${width}-trash`);
            const said = (await page.locator(".o-dropdown--menu a:visible").allInnerTexts()).map((x) => x.trim()).filter(Boolean);
            const wrong = said.filter((x) => /Lock|Share|Edit|Archive|Rename|Move/.test(x));
            return (said.includes("Restore") && !wrong.length) || said;
        });
        if (width === 1440 && line("Create Vendor Bill")) {
            await check("H1", "two clicks on Create Vendor Bill are one bill", async () => {
                const before = await bills();
                await form(await file());
                await (await button("Create Vendor Bill")).dblclick();
                await ui.settle(2000);
                return (await bills()) === before + 1 || [before, await bills()];
            });
            await check("H2", "two clicks on Create Task are one window, and one task", async () => {
                const before = await tasks();
                await form(await file());
                await (await button("Create Task")).dblclick();
                await page.waitForSelector(".modal");
                await ui.settle(1000);
                const windows = await page.locator(".modal").count();
                await page.locator(".modal footer .btn-primary").first().dblclick();
                await ui.settle(2000);
                const made = (await tasks()) - before;
                return (windows === 1 && made === 1) || [windows, made];
            });
        }
        await check(`H${width}`, `no script error, ${width} wide`, async () => !ui.errors.length || ui.errors);
        await ui.browser.close();
    }

    const ui = await open(clerk);
    const {page} = ui;
    page.setDefaultTimeout(8000);
    await check("H3", "a name typed while the pages come in is the name of the file", async () => {
        const id = await file(80);
        await ui.go(`dms.file/${id}`);
        await page.locator(".o_pan_file_actions button:has(.fa-bolt)").click();
        await page.locator(".o-dropdown-item", {hasText: "PDF"}).last().click();
        const field = page.locator(".o_pan_pdf_group input[type=text]").first();
        await field.click({clickCount: 3});
        const images = () => page.locator(".o_pan_pdf_paper img").count();
        const before = await images();
        await page.keyboard.type("Contract 2026 signed", {delay: 120});
        const during = await images();
        await ui.shot("H3-pdf");
        await page.locator(".modal footer .btn-primary").click();
        await ui.settle(2000);
        const made = await admin.call("dms.file", "search_count", [[["directory_id", "=", folder], ["name", "=", "Contract 2026 signed.pdf"]]]);
        return (made === 1 && during > before) || [made, before, during];
    });
    await check("H4", "a Share window that is open since before a colleague changed things", async () => {
        const id = await file();
        const partner = (name) => admin.create("res.partner", {name: `${name} ${RUN}`, email: `${name}-${RUN}@example.com`});
        const rows = [];
        for (const name of ["ann", "ben"]) {
            rows.push(await admin.create("pan.documents.access", {file_id: id, partner_id: await partner(name)}));
        }
        await ui.go(`dms.file/${id}`);
        await page.locator("button[name=action_pan_share]").first().click();
        await page.waitForSelector(".modal .o_data_row");
        await admin.call("pan.documents.access", "unlink", [[rows[0]]]);
        const context = {active_model: "dms.file", active_id: id};
        const share = await own.create("pan.documents.share", {internal_access: "view"}, context);
        await own.call("pan.documents.share", "action_share", [[share]], {context});
        await page.locator(".modal [name=link_access] input").click();
        await page.locator(".o_select_menu_item", {hasText: "Viewer"}).first().click();
        await ui.settle();
        await page.locator(".modal footer button.btn-primary:visible").first().click();
        await ui.settle(1000);
        await ui.shot("H4-share");
        const [now] = await admin.call("dms.file", "read", [[id], ["pan_has_link", "pan_internal_access"]]);
        return (now.pan_has_link && now.pan_internal_access === "view") || now || (await ui.said());
    });
    await check("H5", "an empty section says so", async () => {
        const theirs = await open(w.people.user.login);
        await theirs.files();
        const said = {};
        const trashed = await s.user.call("dms.file", "search_count", [[["pan_section", "=", "trash"]]]);
        for (const name of ["Shared with me", "Starred", "Trash"]) {
            await theirs.choose(name);
            await theirs.settle();
            said[name] = (await theirs.page.locator(".o_nocontent_help").allInnerTexts()).join(" ").trim();
            await theirs.shot(`H5-${name}`);
        }
        await theirs.browser.close();
        return (
            (said["Shared with me"] === "Nothing is shared with you" &&
                said.Starred === "Nothing is starred" &&
                (said.Trash === "The trash is empty" || trashed > 0)) ||
            said
        );
    });
    await check("H6", "Request Document only where one can add files", async () => {
        const group = (who, right) =>
            s.manager.create("dms.access.group", {
                name: `${who.login} looks`,
                explicit_user_ids: [[6, 0, [who.id]]],
                perm_create: right,
                perm_write: right,
            });
        const both = [await group(w.people.manager, true), await group(w.people.user, false)];
        const closed = await s.manager.create("dms.directory", {
            name: `Look ${RUN}`,
            parent_id: w.company,
            inherit_group_ids: false,
            group_ids: [[6, 0, both]],
        });
        const mine = await s.user.create("dms.directory", {name: `Mine ${RUN}`, parent_id: w.company});
        const theirs = await open(w.people.user.login);
        const offers = [];
        for (const id of [closed, mine]) {
            await theirs.go(`dms.directory/${id}`);
            const cog = theirs.page.locator(".o_cp_action_menus button").first();
            const there = await cog.count();
            if (there) {
                await cog.click();
                await theirs.settle();
            }
            offers.push((await theirs.page.locator(".o-dropdown-item", {hasText: "Request Document"}).count()) > 0);
        }
        await theirs.browser.close();
        return (!offers[0] && offers[1]) || offers;
    });
    await check("H7", "a wrong or old link says so, without names", async () => {
        const visitor = new Session();
        const wrong = [];
        for (const path of [`directory/${folder}`, "directory/999999", `file/${await file()}/download`, "file/999999/download"]) {
            const page_ = await visitor.page(`/my/dms/${path}?access_token=nope`);
            if (!page_.text.includes("This link has ended.") || /dms\.|User types/.test(page_.text.split("<main")[1])) {
                wrong.push([path, page_.status]);
            }
        }
        return !wrong.length || wrong;
    });
    await check("H8", "no script error in the windows", async () => !ui.errors.length || ui.errors);
    await ui.browser.close();
    done("hasty");
})();
