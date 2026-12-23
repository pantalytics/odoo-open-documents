// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// Files of customers and orders: from the chatter, the portal and by hand.
const {RUN, check, done, b64} = require("./lib.cjs");
const {world, ref} = require("./people.cjs");

(async () => {
    const w = await world();
    const {admin, sessions: s} = w;
    const contacts = await ref(admin, "base.group_partner_manager");
    for (const who of ["user", "plain", "manager"]) {
        await admin.call("res.users", "write", [[w.people[who].id], {group_ids: [[4, contacts]]}]);
    }
    const partner = await admin.create("res.partner", {name: `Customer ${RUN}`, is_company: true});
    const names = async (model, id, session = admin) => {
        const folders = await admin.call("dms.directory", "search", [[["pan_role", "=", false], ["storage_id.pan_role", "=", "records"], ["res_model", "=", model], ["res_id", "=", id]]]);
        if (folders.length > 1) throw new Error(`${folders.length} folders`);
        return (await session.call("dms.file", "search_read", [[["directory_id", "in", folders]], ["name"]])).map((f) => f.name);
    };
    const post = async (session, id, name, text = "x") => {
        const attachment = await session.create("ir.attachment", {name, datas: b64(text), res_model: "mail.compose.message", res_id: 0});
        await session.call("res.partner", "message_post", [[id]], {body: "b", attachment_ids: [attachment]});
        return attachment;
    };
    await check("C01", "the same image.png three times in the chatter", async () => {
        await post(s.user, partner, "image.png");
        await post(s.user, partner, "image.png");
        await post(s.plain, partner, "image.png");
        const got = (await names("res.partner", partner)).sort().join();
        return got === "image(1).png,image(2).png,image.png" || got;
    });
    for (const [id, name, want] of [
        ["C02", "INV/2026/0001.pdf", "INV-2026-0001.pdf"],
        ["C03", `${"x".repeat(300)}.pdf`, /^x{100,200}\.pdf$/],
        ["C04", "..", "file"],
        ["C05", `טופס 🎉 <img src=x>.txt`, `טופס 🎉 <img src=x>.txt`],
        ["C06", ".", "file(1)"],
    ]) {
        await check(id, `a message with a file named ${name.slice(0, 30)}`, async () => {
            await post(s.user, partner, name);
            const got = await names("res.partner", partner);
            return got.some((n) => (want.test ? want.test(n) : n === want)) || got;
        });
    }
    await check("C07", "an empty file in the chatter", async () => {
        await post(s.user, partner, "nothing.txt", "");
        return (await names("res.partner", partner)).includes("nothing.txt");
    });
    await check("C08", "deleting the attachment takes the file out of Documents", async () => {
        const attachment = await post(s.user, partner, "away.txt");
        await s.plain.call("ir.attachment", "unlink", [[attachment]]);
        return !(await names("res.partner", partner)).includes("away.txt");
    });
    await check("C09", "deleting the file takes the attachment out of the chatter", async () => {
        const attachment = await post(s.user, partner, "gone.txt");
        const [file] = await admin.call("dms.file", "search", [[["attachment_id", "=", attachment]]]);
        await s.user.call("dms.file", "unlink", [[file]]);
        return (await admin.call("ir.attachment", "search_count", [[["id", "=", attachment]]])) === 0;
    });
    await check("C17", "a message with a file over the limit and a small one is posted with both", async () => {
        const before = await names("res.partner", partner);
        const ids = [];
        for (const [name, size] of [["film.mp4", 26 * 1024 * 1024], ["small.txt", 1]]) {
            ids.push(await s.user.create("ir.attachment", {name, datas: Buffer.alloc(size, 65).toString("base64"), res_model: "mail.compose.message", res_id: 0}));
        }
        await s.user.call("res.partner", "message_post", [[partner]], {body: "both", attachment_ids: ids});
        const on = await admin.call("ir.attachment", "search_count", [[["id", "in", ids], ["res_model", "=", "res.partner"], ["res_id", "=", partner]]]);
        const added = (await names("res.partner", partner)).filter((n) => !before.includes(n)).join();
        const notes = await admin.call("mail.message", "search_count", [[["model", "=", "res.partner"], ["res_id", "=", partner], ["body", "ilike", "Not in Documents: film.mp4"]]]);
        return (on === 2 && added === "small.txt" && notes === 1) || [on, added, notes];
    });
    const [{partner_id}] = await admin.call("res.users", "read", [[w.people.portal.id], ["partner_id"]]);
    const [product] = await admin.call("product.product", "search", [[["sale_ok", "=", true]]], {limit: 1});
    const order = await admin.create("sale.order", {partner_id: partner_id[0], order_line: [[0, 0, {product_id: product, product_uom_qty: 1}]]});
    await admin.call("sale.order", "action_quotation_sent", [[order]]);
    await check("C10", "a customer sends po.pdf twice from the portal: one folder, two files", async () => {
        for (let i = 0; i < 2; i++) {
            const page = await s.portal.page(`/my/orders/${order}`);
            const form = new FormData();
            form.append("csrf_token", page.text.match(/csrf_token: "([^"]+)"/)[1]);
            form.append("thread_id", String(order));
            form.append("thread_model", "sale.order");
            form.append("is_pending", "true");
            form.append("ufile", new Blob(["x"]), "po.pdf");
            const sent = await (await s.portal.fetch("/mail/attachment/upload", {method: "POST", body: form})).json();
            const [one] = (sent.data.store_data || sent.data)["ir.attachment"];
            await s.portal.json("/mail/message/post", {
                thread_model: "sale.order",
                thread_id: order,
                post_data: {body: "hi", message_type: "comment", subtype_xmlid: "mail.mt_comment", attachment_ids: [one.id], attachment_tokens: [one.ownership_token]},
            });
        }
        const got = (await names("sale.order", order)).sort().join();
        return got === "po(1).pdf,po.pdf" || got;
    });
    await check("C11", "the customer finds none of it in Documents on the portal", async () => {
        const page = await s.portal.page("/my/dms");
        return page.status === 200 && !page.text.includes("Sales") && !page.text.includes("Customers");
    });
    await check("C12", "Documents pressed twice at once makes one folder", async () => {
        const other = await admin.create("res.partner", {name: `Twice ${RUN}`});
        await Promise.allSettled([1, 2, 3].map(() => s.user.call("res.partner", "action_pan_documents", [[other]])));
        const n = await admin.call("dms.directory", "search_count", [[["res_model", "=", "res.partner"], ["res_id", "=", other], ["storage_id.pan_role", "=", "records"]]]);
        return n === 1 || n;
    });
    await check("C13", "an archived customer keeps the folder and its files", async () => {
        await admin.call("res.partner", "action_archive", [[partner]]);
        const got = await names("res.partner", partner, s.user);
        await admin.call("res.partner", "action_unarchive", [[partner]]);
        return got.includes("image.png") || got;
    });
    await check("C14", "a deleted customer takes its folder along", async () => {
        const gone = await admin.create("res.partner", {name: `Gone ${RUN}`, is_company: true});
        await post(admin, gone, "x.txt");
        await admin.call("res.partner", "unlink", [[gone]]);
        return (await admin.call("dms.directory", "search_count", [[["res_model", "=", "res.partner"], ["res_id", "=", gone]]])) === 0;
    });
    await check("C15", "a project closed to someone closes its files that moment", async () => {
        const users = await ref(admin, "project.group_project_user");
        await admin.call("res.users", "write", [[w.people.user.id], {group_ids: [[4, users]]}]);
        const project = await admin.create("project.project", {name: `Open ${RUN}`, privacy_visibility: "employees"});
        await admin.create("ir.attachment", {name: "p.txt", datas: b64("x"), res_model: "project.project", res_id: project});
        const before = await names("project.project", project, s.user);
        await admin.call("project.project", "write", [[project], {privacy_visibility: "followers"}]);
        const after = await names("project.project", project, s.user);
        return (before.join() === "p.txt" && after.length === 0) || [before, after];
    });
    await check("C16", "a customer named with a slash, HTML and emoji gets a folder", async () => {
        const id = await admin.create("res.partner", {name: `A/B <b>${RUN}</b> 🎉`, is_company: true});
        await post(admin, id, "x.txt");
        return (await names("res.partner", id)).join() === "x.txt";
    });
    done("chatter");
})();
