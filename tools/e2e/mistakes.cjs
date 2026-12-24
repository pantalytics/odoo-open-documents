// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// What goes wrong between people: locks, folders in the wrong place, names that are taken, copies.
const {RUN, check, done, refused, until, upload, withCsrf} = require("./lib.cjs");
const {world, ref} = require("./people.cjs");
const {open} = require("./browser.cjs");

(async () => {
    const w = await world();
    const {admin, sessions: s, file} = w;
    const contacts = await ref(admin, "base.group_partner_manager");
    for (const who of ["user", "manager"]) await admin.call("res.users", "write", [[w.people[who].id], {group_ids: [[4, contacts]]}]);
    await withCsrf(s.user);
    const folder = (session, name, parent_id, more = {}) => session.create("dms.directory", {name: `${name} ${RUN}`, parent_id, ...more});
    const top = await folder(s.user, "Mistakes", w.company);
    const names = async (id) => (await admin.call("dms.file", "search_read", [[["directory_id", "=", id]], ["name"]])).map((f) => f.name).sort().join();
    const customer = (name, more = {}) => admin.create("res.partner", {name: `${name} ${RUN}`, is_company: true, ...more});
    const folderOf = async (id, model = "res.partner") => (await admin.call("dms.directory", "search_read", [[["res_model", "=", model], ["res_id", "=", id], ["storage_id.pan_role", "=", "records"]], ["name"]]));
    const field = async (model, id, name) => (await admin.call(model, "read", [[id], [name]]))[0][name];

    // Copies, names that are taken, moves
    await check("D17", "a folder with forms is copied for a project: the names stay", async () => {
        const forms = await folder(s.user, "Forms", top);
        const below = await s.user.create("dms.directory", {name: "Drawings", parent_id: forms});
        await file(s.user, forms, "quote.txt", "1");
        await file(s.user, forms, "quote(1).txt", "2");
        await file(s.user, below, "plan.txt", "3");
        const [copy] = [await s.user.call("dms.directory", "copy", [[forms]])].flat();
        const [inside] = await admin.call("dms.directory", "search_read", [[["parent_id", "=", copy]], ["name"]]);
        const got = [await names(copy), inside.name, await names(inside.id)].join(" | ");
        return got === "quote(1).txt,quote.txt | Drawings | plan.txt" || got;
    });
    await check("D18", "two archived files of one name come back together", async () => {
        const id = await folder(s.user, "Twice", top);
        const ids = [];
        for (const text of ["1", "2"]) {
            ids.push(await file(s.user, id, "a.txt", text));
            await s.user.call("dms.file", "action_archive", [[ids.at(-1)]]);
        }
        await s.user.call("dms.file", "action_unarchive", [ids]);
        return (await names(id)) === "a(1).txt,a.txt" || names(id);
    });
    await check("D19", "thirty files are moved and one name is taken: that name is said, all stay", async () => {
        const [from, to] = [await folder(s.user, "From", top), await folder(s.user, "To", top)];
        const ids = [];
        for (let i = 0; i < 30; i++) ids.push(await file(s.user, from, `${i}.txt`, "x"));
        await file(s.user, to, "17.txt", "y");
        const said = await refused(s.user.call("dms.file", "write", [ids, {directory_id: to}]));
        return (/17\.txt/.test(said) && (await names(to)) === "17.txt") || said;
    });
    await check("D20", "two people move one file at the same moment", async () => {
        const [a, b, c] = [await folder(s.user, "A", top), await folder(s.user, "B", top), await folder(s.user, "C", top)];
        const id = await file(s.user, a, "race.txt", "x");
        await Promise.allSettled([s.user.call("dms.file", "write", [[id], {directory_id: b}]), s.manager.call("dms.file", "write", [[id], {directory_id: c}])]);
        const at = (await field("dms.file", id, "directory_id"))[0];
        return at === b || at === c || at;
    });
    await check("D21", "a customer's folder is put into another customer's: refused, so deleting one keeps the other", async () => {
        const [one, other] = [await customer("One"), await customer("Other")];
        const [mine] = await folderOf(one);
        const [theirs] = await folderOf(other);
        await file(s.user, mine.id, "contract.txt", "x");
        const said = await refused(s.user.call("dms.directory", "write", [[mine.id], {parent_id: theirs.id}]));
        await admin.call("res.partner", "unlink", [[other]]);
        return (/stays where it is/.test(said) && (await names(mine.id)) === "contract.txt") || said;
    });
    await check("D22", "a folder is deleted while someone uploads into it", async () => {
        const id = await folder(s.manager, "Going", top);
        const files = [...Array(8)].map((_, i) => [`${i}.txt`, "x"]);
        await Promise.allSettled([upload(s.user, id, files), s.manager.call("dms.directory", "unlink", [[id]])]);
        const there = await admin.call("dms.directory", "search_count", [[["id", "=", id]]]);
        const lost = await admin.call("dms.file", "search_count", [[["directory_id", "=", id]]]);
        return there === 1 || lost === 0 || [there, lost];
    });
    await check("D23", "a rename in a tab that was open while the folder moved keeps the move", async () => {
        const [a, b] = [await folder(s.user, "Tab", top), await folder(s.user, "Place", top)];
        await s.manager.call("dms.directory", "write", [[a], {parent_id: b}]);
        await s.user.call("dms.directory", "web_save", [[a], {name: `Tab 2 ${RUN}`}], {specification: {name: {}}});
        return (await field("dms.directory", a, "complete_name")).endsWith(`Place ${RUN} / Tab 2 ${RUN}`);
    });
    await check("L35", "a copy of a shared folder has no link", async () => {
        const id = await folder(s.manager, "Shared", top);
        await s.manager.call("dms.directory", "get_portal_url", [[id]]);
        const [copy] = [await s.manager.call("dms.directory", "copy", [[id]])].flat();
        return Boolean(await field("dms.directory", id, "access_token")) && !(await field("dms.directory", copy, "access_token"));
    });

    // Who sees what, when it changes
    await check("A07", "someone is taken out of an access group while logged in", async () => {
        const group = await admin.create("dms.access.group", {name: `Board ${RUN}`, explicit_user_ids: [[6, 0, [w.people.user.id, w.people.manager.id]]], perm_create: true, perm_write: true});
        const id = await folder(s.manager, "Board", top, {inherit_group_ids: false, group_ids: [[6, 0, [group]]]});
        const one = await file(s.manager, id, "minutes.txt", "x");
        const sees = () => s.user.call("dms.file", "search_count", [[["id", "=", one]]]);
        const before = await sees();
        await admin.call("dms.access.group", "write", [[group], {explicit_user_ids: [[3, w.people.user.id]]}]);
        const page = await s.user.page(`/web/content/dms.file/${one}/content`);
        return (before === 1 && (await sees()) === 0 && page.status === 404) || [before, page.status];
    });
    await check("A08", "a customer becomes one of another company: its files close here", async () => {
        const id = await customer("Moves");
        const [mine] = await folderOf(id);
        const one = await file(s.user, mine.id, "price.txt", "x");
        const sees = (who) => s[who].call("dms.file", "search_count", [[["id", "=", one]]]);
        const before = [await sees("user"), await sees("elsewhere")];
        await admin.call("res.partner", "write", [[id], {company_id: w.there}], {context: {allowed_company_ids: [w.here, w.there]}});
        const after = [await sees("user"), await sees("elsewhere")];
        return after.join() === "0,1" || [before, after];
    });
    await check("A09", "a portal user in an access group opens that folder, and no other by its address", async () => {
        const group = await admin.create("dms.access.group", {name: `Customer ${RUN}`, explicit_user_ids: [[6, 0, [w.people.portal.id]]]});
        const id = await folder(s.manager, "For them", top, {group_ids: [[6, 0, [group]]]});
        await file(s.manager, id, "offer.txt", "x");
        const secret = await file(s.manager, top, "secret.txt", "x");
        const page = await s.portal.page(`/my/dms/directory/${id}`);
        const other = await s.portal.page(`/my/dms/directory/${top}`);
        const got = await s.portal.page(`/my/dms/file/${secret}/download`);
        return (page.text.includes("offer.txt") && !other.text.includes("secret.txt") && !/^x$/.test(got.text)) || [page.status, other.status];
    });
    await check("C22", "Confirm pressed twice on an order, and thirty confirmed at once: a folder each", async () => {
        const partner_id = await customer("Orders");
        const ids = [];
        for (let i = 0; i < 30; i++) ids.push(await admin.create("sale.order", {partner_id}));
        await Promise.allSettled([1, 2].map(() => admin.call("sale.order", "action_confirm", [[ids[0]]])));
        await admin.call("sale.order", "action_confirm", [ids.slice(1)]);
        const counts = await Promise.all(ids.map(async (id) => (await folderOf(id, "sale.order")).length));
        return counts.every((n) => n === 1) || counts;
    });
    await check("C23", "an import of customers with one name twice", async () => {
        const rows = [`Import ${RUN}`, `Import ${RUN}`, `=Import/${RUN}`].map((name) => [name, "True"]);
        const said = await admin.call("res.partner", "load", [["name", "is_company"], rows]);
        const got = (await Promise.all(said.ids.map((id) => folderOf(id)))).flat().map((f) => f.name);
        return new Set(got).size === 3 || got;
    });

    // Locks
    const locked = await file(s.user, top, "locked.txt", "x");
    await s.user.call("dms.file", "lock", [[locked]]);
    const ui = await open(w.people.manager.login);
    const {page} = ui;
    page.setDefaultTimeout(10000);
    await check("K02", "a file is locked by someone who left: a manager unlocks it", async () => {
        await admin.call("res.users", "write", [[w.people.user.id], {active: false}]);
        await ui.go(`action-dms.action_dms_file/${locked}`);
        await ui.shot("K02");
        await page.setViewportSize({width: 390, height: 844});
        await ui.shot("K02-phone");
        await page.setViewportSize({width: 1440, height: 900});
        await page.locator(".o_statusbar_buttons button:visible", {hasText: "Unlock"}).click();
        await page.locator(".modal button.btn-primary").click();
        const open_ = await until(async () => !(await field("dms.file", locked, "locked_by")));
        await admin.call("res.users", "write", [[w.people.user.id], {active: true}]);
        await s.manager.call("dms.file", "write", [[locked], {name: "unlocked.txt"}]);
        return open_ && ui.errors.length === 0;
    });
    await check("K03", "a colleague who is no manager cannot, and has no button", async () => {
        await s.manager.call("dms.file", "lock", [[locked]]);
        await s.user.login(w.people.user.login);
        const said = await refused(s.user.call("dms.file", "unlock", [[locked]]));
        const theirs = await open(w.people.user.login);
        await theirs.go(`action-dms.action_dms_file/${locked}`);
        const buttons = await theirs.page.locator("button:visible", {hasText: "Unlock"}).count();
        await theirs.browser.close();
        await s.manager.call("dms.file", "unlock", [[locked]]);
        return (Boolean(said) && buttons === 0) || [said, buttons];
    });
    await ui.browser.close();

    // The wrong folder, and a connection that is gone
    await withCsrf(s.user);
    const desk = await open(w.people.user.login);
    const send = async (files) => {
        const asked = desk.page.waitForEvent("filechooser", {timeout: 8000});
        await desk.page.locator("button:visible", {hasText: /^\s*Upload\s*$/}).first().click();
        await (await asked).setFiles(files.map((name) => ({name, mimeType: "text/plain", buffer: Buffer.from("x")})));
        await desk.page.waitForSelector(".o_blockUI", {state: "detached"});
        await desk.settle(800);
    };
    await check("U25", "an upload into Customers itself: told to open a customer", async () => {
        await desk.files();
        await desk.choose("Customers");
        await send(["a.txt"]);
        await desk.shot("U25");
        return /Choose the folder of one customer/.test(await desk.said()) || desk.said();
    });
    await check("U26", "a new folder in the folder of a customer: told why not", async () => {
        const [mine] = await folderOf(await customer("Sub"));
        const said = await refused(folder(s.user, "Below", mine.id));
        return /each customer, project or order has one/.test(said) || said;
    });
    await check("U23", "the connection is lost after two of fifteen files: one message with the names, not thirteen", async () => {
        await desk.files();
        await desk.choose("Company", `Mistakes ${RUN}`);
        let n = 0;
        await desk.page.route("**/web/binary/upload_dms_file", (route) => (n++ > 1 ? route.abort("connectionreset") : route.continue()));
        await send([...Array(15)].map((_, i) => `net${i}.txt`));
        await desk.page.unroute("**/web/binary/upload_dms_file");
        await desk.shot("U23");
        const said = await desk.said();
        desk.errors.splice(0);
        const at = await desk.page.locator(".o_notification").count();
        return (at === 1 && /net2\.txt.*net11\.txt.*\+3/.test(said)) || [at, said];
    });
    await check("U24", "the page is refreshed during an upload: what was in is in, once", async () => {
        await desk.files();
        await desk.choose("Company", `Mistakes ${RUN}`);
        const asked = desk.page.waitForEvent("filechooser", {timeout: 8000});
        await desk.page.locator("button:visible", {hasText: /^\s*Upload\s*$/}).first().click();
        await (await asked).setFiles([...Array(20)].map((_, i) => ({name: `ref${i}.txt`, mimeType: "text/plain", buffer: Buffer.from("x")})));
        await desk.page.waitForTimeout(700);
        await desk.page.reload();
        await desk.settle(1500);
        const got = (await names(top)).split(",").filter((name) => name.startsWith("ref"));
        return new Set(got).size === got.length && got.every((name) => !name.includes("("));
    });
    await check("C18", "a customer made from a quotation with an address: the folder has the name", async () => {
        const seller = await open("admin");
        const name = `Quoted ${RUN}`;
        await seller.go("action-sale.action_quotations/new");
        await seller.page.locator("div[name=partner_id] input").fill(name);
        await seller.page.locator(".o-autocomplete--dropdown-menu li", {hasText: "Create and edit"}).click();
        await seller.page.locator(".modal label", {hasText: "Company"}).first().click().catch(() => 0);
        await seller.page.locator(".modal div[name=street] input").fill("Dorpsstraat 1");
        await seller.page.locator(".modal button:visible", {hasText: "Save"}).first().click();
        const made = async () => (await admin.call("res.partner", "search", [[["name", "=", name]]]))[0];
        await until(made);
        await seller.browser.close();
        const [mine] = await folderOf(await made());
        return mine?.name === name || mine;
    });
    await desk.browser.close();
    done("mistakes");
})();
