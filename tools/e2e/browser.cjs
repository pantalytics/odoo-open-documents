// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// The Documents screens as someone sees them, for the checks that need a browser.
const {chromium} = require("playwright");
const {BASE} = require("./lib.cjs");

async function open(login, {password = login, phone = false, width = 1440} = {}) {
    const browser = await chromium.launch();
    const context = await browser.newContext(
        phone
            ? {viewport: {width: 390, height: 844}, hasTouch: true, isMobile: true}
            : {viewport: {width, height: 900}}
    );
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (error) => errors.push(String(error).slice(0, 200)));
    page.on("response", (r) => r.status() >= 500 && errors.push(`${r.status()} ${r.url()}`));
    await page.goto(`${BASE}/web/login`);
    await page.fill("#login", login);
    await page.fill("#password", password);
    await page.click("button[type=submit]");
    await page.waitForSelector(".o_navbar", {timeout: 60000});
    const ui = {
        browser,
        context,
        page,
        errors,
        settle: async (ms = 400) => {
            await page.waitForLoadState("networkidle", {timeout: 2000}).catch(() => {});
            await page.waitForTimeout(ms);
        },
        async go(path) {
            await page.goto(`${BASE}/odoo/${path}`);
            await page.waitForSelector(".o_action_manager > *", {timeout: 30000});
            await ui.settle();
        },
        files: () => ui.go("action-dms.action_dms_file"),
        folders: () => ui.go("action-dms.action_dms_directory"),
        // Choose a folder in the tree, by the names above it.
        async choose(...names) {
            for (const [i, name] of names.entries()) {
                const row = page
                    .locator(".o_search_panel_category_value > header")
                    .filter({has: page.locator(`.o_search_panel_label_title:text-is("${name}")`)})
                    .first();
                if (i === names.length - 1) {
                    await row.locator(".o_search_panel_label_title").click();
                } else if (await row.locator(".fa-caret-right").count()) {
                    await row.locator(".o_toggle_fold").click();
                }
                await page.mouse.move(900, 5); // the tooltip covers the next one
                await ui.settle(300);
            }
        },
        async pick(files) {
            await page.locator("input[type=file][name=ufile]").setInputFiles(files);
            await ui.settle(800);
        },
        // Drop files on the screen: [{name, text}]
        async drop(files) {
            const data = await page.evaluateHandle((items) => {
                const transfer = new DataTransfer();
                for (const {name, text} of items) {
                    transfer.items.add(new File([text], name));
                }
                return transfer;
            }, files);
            const zone = page.locator(".o_kanban_renderer, .o_list_renderer, .o_content").first();
            await zone.dispatchEvent("dragover", {dataTransfer: data});
            await zone.dispatchEvent("drop", {dataTransfer: data});
            await ui.settle(800);
        },
        said: async () => (await page.locator(".o_notification, .o_error_dialog, .modal").allInnerTexts()).join(" | "),
        shot: (name) => process.env.SHOTS && page.screenshot({path: `${process.env.SHOTS}/${name}.png`}),
    };
    return ui;
}

module.exports = {open};
