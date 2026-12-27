// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// What a link opens, and what it does not, for a visitor who is not signed in.
const {RUN, Session, check, done, b64} = require("./lib.cjs");
const {world} = require("./people.cjs");

(async () => {
    const w = await world();
    const {admin, sessions: s} = w;
    const visitor = s.public;
    const token = async (model, id) => {
        const url = await admin.call(model, "get_portal_url", [[id]]);
        return new URL(url, "http://x").searchParams.get("access_token");
    };
    const page = (folder, key, session = visitor) => session.page(`/my/dms/directory/${folder}?access_token=${key}`);
    const download = (id, key, session = visitor) => session.page(`/my/dms/file/${id}/download?access_token=${key}`);
    const shared = await admin.create("dms.directory", {name: `Shared ${RUN}`, parent_id: w.company});
    const sub = await admin.create("dms.directory", {name: `Sub ${RUN}`, parent_id: shared});
    const first = await w.file(admin, shared, "first.txt", "first");
    const key = await token("dms.directory", shared);

    await check("L01", "a shared folder shows its files and folders to a visitor", async () => {
        const {status, text} = await page(shared, key);
        return (status === 200 && text.includes("first.txt") && text.includes(`Sub ${RUN}`)) || status;
    });
    await check("L02", "a file in it downloads", async () => (await download(first, key)).text === "first");
    await check("L03", "a file added after sharing is there too", async () => {
        const later = await w.file(admin, sub, "later.txt", "later");
        return (await download(later, key)).text === "later" && (await page(sub, key)).text.includes("later.txt");
    });
    for (const [id, wrong] of [["L04", "nope"], ["L05", ""], ["L06", key.slice(0, -1)], ["L07", "%25"]]) {
        await check(id, `a wrong link opens nothing: ${JSON.stringify(wrong.slice(-6))}`, async () => {
            const got = [await page(shared, wrong), await download(first, wrong)];
            return got.every((r) => r.status < 500 && r.text !== "first" && !r.text.includes("first.txt")) || got.map((r) => r.status);
        });
    }
    await check("L08", "the link of a folder does not open the folder above", async () => {
        const r = await page(w.company, key);
        return !r.text.includes("Inbox");
    });
    const own = await w.file(admin, shared, "own.txt", "own");
    const own_key = await token("dms.file", own);
    await check("L09", "the link of a file opens that file and nothing else", async () =>
        (await download(own, own_key)).text === "own" &&
        (await download(first, own_key)).text !== "first" &&
        !(await page(shared, own_key)).text.includes("first.txt")
    );
    await check("L10", "an archived file is closed for the link of the folder and its own", async () => {
        await admin.call("dms.file", "action_archive", [[own]]);
        const got = [await download(own, own_key), await download(own, key), await visitor.page(`/web/content/dms.file/${own}/content?access_token=${own_key}`)];
        return got.every((r) => r.text !== "own" && r.status < 500) || got.map((r) => r.text.slice(0, 20));
    });
    await check("L27", "a link stays after a move in the same folder tree, and ends when the file closes further", async () => {
        const id = await w.file(admin, shared, "moves.txt", "moves");
        const its = await token("dms.file", id);
        await admin.call("dms.file", "write", [[id], {directory_id: sub}]);
        const moved = (await download(id, its)).text;
        const pay = await admin.create("dms.access.group", {name: `Pay ${RUN}`});
        await admin.call("dms.file", "write", [[id], {pan_access_group_ids: [[4, pay]]}]);
        const after = (await download(id, its)).text;
        const notes = await admin.call("mail.message", "search_count", [[["model", "=", "dms.file"], ["res_id", "=", id], ["body", "ilike", "Link ended: access changed."]]]);
        return (moved === "moves" && after !== "moves" && notes === 1) || [moved, after.slice(0, 40), notes];
    });
    await check("L28", "nonsense in the link opens the page of a wrong link", async () => {
        const got = [await page(shared, "a%00b"), await download(first, "a%00b")];
        return got.every((r) => r.status < 500 && r.text !== "first" && !r.text.includes("first.txt")) || got.map((r) => r.status);
    });
    await check("L11", "an empty file downloads as an empty file", async () => {
        const id = await w.file(admin, shared, "empty.txt", "");
        const r = await download(id, key);
        return (r.status === 200 && r.bytes.length === 0) || r.status;
    });
    const odd = `Übersicht "½" <b>שלום<b> 🎉 'x';.txt`;
    await check("L12", "a file with a strange name shows and downloads", async () => {
        const id = await w.file(admin, shared, odd, "odd");
        const list = await page(shared, key);
        const r = await download(id, key);
        return (r.text === "odd" && list.status === 200 && !list.text.includes("<b>שלום<b>")) || [r.status, list.status];
    });
    for (const [id, name, text] of [
        ["L13", "page.html", "<html><script>document.title='ran'</script></html>"],
        ["L14", "logo.svg", "<svg xmlns='http://www.w3.org/2000/svg'><script>1</script></svg>"],
    ]) {
        await check(id, `${name} with a script is a download or cannot run it`, async () => {
            const file = await w.file(admin, shared, name, text);
            const a = await download(file, key);
            const b = await visitor.page(`/web/content/dms.file/${file}/content?access_token=${key}`);
            const c = await visitor.page(`/web/content/dms.file/${file}/content?access_token=${key}&mimetype=text/html`);
            const d = await visitor.page(`/web/image/dms.file/${file}/image_1920?access_token=${key}`);
            const safe = (r) =>
                (r.headers.get("content-disposition") || "").startsWith("attachment") ||
                /default-src 'none'/.test(r.headers.get("content-security-policy") || "") ||
                /octet-stream|text\/plain|image\/(png|gif)/.test(r.headers.get("content-type"));
            return [a, b, c, d].map((r) => safe(r) || `${r.headers.get("content-type")} ${r.headers.get("content-security-policy")}`).every((x) => x === true) ||
                [a, b, c, d].map((r) => r.headers.get("content-type"));
        });
    }
    await check("L15", "a visitor with a link cannot read what colleagues wrote about the file", async () => {
        const id = await w.file(admin, shared, "talk.txt", "x");
        await admin.call("dms.file", "message_post", [[id]], {body: "internalnote", subtype_xmlid: "mail.mt_note"});
        await admin.call("dms.file", "message_post", [[id]], {body: "internalcomment", subtype_xmlid: "mail.mt_comment", message_type: "comment"});
        await admin.call("dms.directory", "message_post", [[shared]], {body: "internalcomment", subtype_xmlid: "mail.mt_comment", message_type: "comment"});
        const said = [];
        for (const [model, record, k] of [["dms.file", id, await token("dms.file", id)], ["dms.directory", shared, key]]) {
            for (const route of ["/mail/chatter_fetch", "/mail/thread/messages"]) {
                try {
                    said.push(JSON.stringify(await visitor.json(route, {thread_model: model, thread_id: record, token: k})));
                } catch {
                    // refused
                }
            }
        }
        return !said.some((text) => text.includes("internal")) || said.filter((t) => t.includes("internal")).map((t) => t.match(/internal\w+/g));
    });
    await check("L16", "a visitor with a link cannot write on the file", async () => {
        const id = await w.file(admin, shared, "write.txt", "x");
        const k = await token("dms.file", id);
        await visitor.json("/mail/message/post", {
            thread_model: "dms.file", thread_id: id, token: k,
            post_data: {body: "spam", message_type: "comment", subtype_xmlid: "mail.mt_comment"},
        }).catch(() => {});
        const n = await admin.call("mail.message", "search_count", [[["model", "=", "dms.file"], ["res_id", "=", id], ["body", "ilike", "spam"]]]);
        return n === 0 || n;
    });
    for (const who of ["portal", "user", "elsewhere"]) {
        await check("L17", `the link works for ${who}, signed in`, async () => {
            const r = await download(first, key, s[who]);
            const p = await page(shared, key, s[who]);
            return (r.text === "first" && p.text.includes("first.txt")) || [r.status, p.status];
        });
    }
    await check("L18", "a link in a mail leads a visitor to the folder", async () => {
        const wizard = await admin.create("wizard.dms.share", {res_model: "dms.directory", res_id: shared, partner_ids: []}, {active_model: "dms.directory", active_id: shared});
        const [{share_link}] = await admin.call("wizard.dms.share", "read", [[wizard], ["share_link"]]);
        const r = await new Session().page(share_link.replace(/^https?:\/\/[^/]+/, ""));
        return r.text.includes("first.txt") || [r.status, r.url, share_link];
    });
    await check("L19", "a deleted folder leaves a link that opens nothing, and no error", async () => {
        const gone = await admin.create("dms.directory", {name: `Gone ${RUN}`, parent_id: w.company});
        const k = await token("dms.directory", gone);
        await admin.call("dms.directory", "unlink", [[gone]]);
        const r = await page(gone, k);
        return r.status < 500 || r.status;
    });
    await check("L20", "a folder of 300 files opens", async () => {
        const many = await admin.create("dms.directory", {name: `Many ${RUN}`, parent_id: w.company});
        await admin.call("dms.file", "create", [[...Array(300)].map((_, i) => ({name: `f${i}.txt`, directory_id: many, content: b64(`f${i}`)}))].map((x) => [x][0] && x));
        const k = await token("dms.directory", many);
        const from = Date.now();
        const r = await page(many, k);
        const took = Date.now() - from;
        return (r.text.includes("f299.txt") && took < 6000) || [r.status, took];
    });
    await check("L21", "searching in a shared folder finds only what the link opens", async () => {
        const r = await visitor.page(`/my/dms/directory/${shared}?access_token=${key}&search_in=name&search=first`);
        return r.status === 200 && r.text.includes("first.txt") && !r.text.includes("odd");
    });
    await check("L22", "strange sort and search values give no error", async () => {
        const got = [];
        for (const q of ["sortby=zzz", "search_in=zzz&search=a", "search=%25&search_in=name", "filterby=zzz"]) {
            got.push((await visitor.page(`/my/dms/directory/${shared}?access_token=${key}&${q}`)).status);
        }
        return got.every((x) => x < 500) || got;
    });
    await check("L23", "stop sharing: the old link is closed, sharing again makes another", async () => {
        const id = await w.file(admin, shared, "stop.txt", "stop");
        const old = await token("dms.file", id);
        await s.manager.call("dms.file", "action_pan_stop_sharing", [[id]]);
        const closed = (await download(id, old)).text !== "stop";
        const again = await token("dms.file", id);
        return closed && again !== old && (await download(id, again)).text === "stop" && (await download(id, old)).text !== "stop";
    });
    const day = (n) => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);
    await check("L24", "a link that ended opens nothing, one that ends today still does", async () => {
        const folder = await admin.create("dms.directory", {name: `Until ${RUN}`, parent_id: w.company});
        const id = await w.file(admin, folder, "until.txt", "until");
        const k = await token("dms.directory", folder);
        const own = await token("dms.file", id);
        const opens = async () => [(await download(id, k)).text === "until", (await download(id, own)).text === "until", (await page(folder, k)).text.includes("until.txt")].join();
        // A day that is over is refused on the screens: here time went by.
        const until_ = async (model, record, date) => {
            const [kind] = await admin.call("ir.model", "search", [[["model", "=", model]]]);
            const value = date ? `'${date}'` : "False";
            const code = `env['${model}'].sudo().browse(${record}).write({'pan_link_until': ${value}})`;
            const action = await admin.create("ir.actions.server", {name: `Until ${RUN}`, model_id: kind, state: "code", code});
            await admin.call("ir.actions.server", "run", [[action]]);
            await admin.call("ir.actions.server", "unlink", [[action]]);
        };
        const said = [];
        for (const [f, d] of [[day(0), day(0)], [day(-1), false], [false, day(-1)], [false, false]]) {
            await until_("dms.directory", folder, f);
            await until_("dms.file", id, d);
            said.push(await opens());
        }
        const want = ["true,true,true", "false,true,false", "true,false,true", "true,true,true"];
        return JSON.stringify(said) === JSON.stringify(want) || said;
    });
    await check("L25", "someone who only reads cannot stop a link", async () => {
        const board = await admin.create("dms.access.group", {name: `Readers ${RUN}`, explicit_user_ids: [[6, 0, [w.people.user.id]]]});
        const folder = await admin.create("dms.directory", {name: `Read ${RUN}`, parent_id: w.company, inherit_group_ids: false, group_ids: [[6, 0, [board, 5]]]});
        const k = await token("dms.directory", folder);
        const no = await s.user.call("dms.directory", "action_pan_stop_sharing", [[folder]]).then(() => false, () => true);
        return no && (await page(folder, k)).status === 200 && (await page(folder, k)).text.includes(`Read ${RUN}`);
    });
    done("links");
})();
