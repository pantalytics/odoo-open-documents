// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// Tries to reach files one may not see, over JSON-RPC and by address.
const {RUN, check, done, refused, b64} = require("./lib.cjs");
const {world} = require("./people.cjs");

(async () => {
    const w = await world();
    const {admin, sessions: s} = w;
    const word = `hidden${RUN}`;
    const theirs = `theirs${RUN}`; // of the other company, which some may see
    const group = await admin.create("dms.access.group", {
        name: `Board ${RUN}`,
        perm_create: true,
        perm_write: true,
        perm_unlink: true,
        explicit_user_ids: [[6, 0, [2]]],
    });
    const board = await admin.create("dms.directory", {
        name: `Board ${word}`,
        parent_id: w.company,
        inherit_group_ids: false,
        group_ids: [[6, 0, [group]]],
        pan_company_id: false,
    });
    const png =
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==";
    const targets = {
        "in a closed folder": await w.file(admin, board, `plan ${word}.txt`, word, {pan_company_id: false}),
        "only for others": await w.file(admin, w.inbox, `only ${word}.txt`, word, {
            pan_access_group_ids: [[6, 0, [group]]],
            pan_company_id: false,
        }),
        "of another company": await w.file(admin, w.inbox, `other ${theirs}.txt`, theirs, {
            pan_company_id: w.there,
        }),
    };
    const picture = await admin.create("dms.file", {name: `p ${word}.png`, directory_id: board, content: png});
    // The record of someone else: a contact is open to colleagues, so an order or a project is needed.
    const project = await admin.create("project.project", {name: `Closed ${RUN}`, privacy_visibility: "followers"});
    await admin.call("project.project", "message_post", [[project]], {
        body: word,
        attachment_ids: [
            await admin.create("ir.attachment", {name: `project ${word}.txt`, datas: b64(word), res_model: "project.project", res_id: project}),
        ],
    });
    [targets["of a closed project"]] = await admin.call("dms.file", "search", [[["name", "ilike", `project ${word}`]]]);
    await admin.call("dms.file", "message_post", [Object.values(targets)], {}).catch(() => {});
    for (const id of Object.values(targets)) {
        await admin.call("dms.file", "message_post", [[id]], {body: `note ${id === targets["of another company"] ? theirs : word}`});
        await admin.call("dms.file", "get_portal_url", [[id]]).catch(() => {});
    }
    await admin.call("dms.directory", "get_portal_url", [[board]]);
    const [{access_token: token}] = await admin.call("dms.directory", "read", [[board], ["access_token"]]);

    let mine = null;
    let words = [];
    const leaks = (value) => {
        const text = JSON.stringify(value) || "";
        return words.some((one) => text.includes(one) || text.includes(b64(one).slice(0, 12)));
    };
    for (const who of ["user", "plain", "portal", "elsewhere"]) {
        const me = s[who];
        words = who === "elsewhere" ? [word] : [word, theirs];
        if (who !== "portal" && who !== "plain") {
            mine = await me.create("dms.directory", {name: `Mine ${who} ${RUN}`, parent_id: w.company});
        }
        for (const [where, id] of Object.entries(targets)) {
            if (who === "elsewhere" && where === "of another company") {
                await check(`R-${who}`, `${who} reads the file of the own company`, async () =>
                    JSON.stringify(await me.call("dms.file", "read", [[id], ["name"]])).includes(theirs)
                );
                continue;
            }
            const attachments = await admin.call("ir.attachment", "search", [
                [["res_model", "=", "dms.file"], ["res_id", "=", id], ["res_field", "!=", false]],
            ]);
            const [{attachment_id}] = await admin.call("dms.file", "read", [[id], ["attachment_id"]]);
            if (attachment_id) {
                attachments.push(attachment_id[0]);
            }
            const tries = {
                read: () => me.call("dms.file", "read", [[id], ["name", "content", "content_file"]]),
                web_read: () => me.call("dms.file", "web_read", [[id]], {specification: {name: {}, directory_id: {fields: {display_name: {}}}}}),
                search: () => me.call("dms.file", "search_read", [[["id", "=", id]], ["name"]]),
                name_search: () => me.call("dms.file", "name_search", [word]),
                search_total: async () => ((await me.call("dms.file", "search_count", [[["name", "ilike", word]]])) ? word : ""),
                group: () => me.call("dms.file", "formatted_read_group", [[["id", "=", id]], ["name"], ["__count"]]),
                export: () => me.call("dms.file", "export_data", [[id], ["name"]]),
                onchange: () => me.call("dms.file", "onchange", [[id], {}, [], {name: {}, content: {}}]),
                copy: async () => (await me.call("dms.file", "copy", [[id]])) && word,
                write: async () => (await me.call("dms.file", "write", [[id], {name: "x"}])) && word,
                lock: async () => {
                    await me.call("dms.file", "lock", [[id]]);
                    return word;
                },
                unlink: async () => (await me.call("dms.file", "unlink", [[id]])) && word,
                pull_in: async () => {
                    if (!mine) return "";
                    await me.call("dms.directory", "write", [[mine], {file_ids: [[4, id]]}]);
                    return word;
                },
                pull_in_change: async () => {
                    if (!mine) return "";
                    await me.call("dms.directory", "write", [[mine], {file_ids: [[1, id, {name: "x"}]]}]);
                    return word;
                },
                portal_url: () => me.call("dms.file", "get_portal_url", [[id]]).then(() => word),
                messages: () => me.call("mail.message", "search_read", [[["model", "=", "dms.file"], ["res_id", "=", id]], ["body"]]),
                thread: () => me.json("/mail/thread/messages", {thread_model: "dms.file", thread_id: id}),
                "thread data": () => me.json("/mail/data", {fetch_params: [["mail.thread", {thread_model: "dms.file", thread_id: id, request_list: ["followers", "attachments", "activities"]}]]}),
                chatter: () => me.json("/mail/chatter_fetch", {thread_model: "dms.file", thread_id: id}),
                attachments: () =>
                    me.call("ir.attachment", "search_read", [
                        [["res_model", "=", "dms.file"], ["res_id", "=", id], ["res_field", "!=", false]],
                        ["name", "datas"],
                    ]),
                attachment_read: () => me.call("ir.attachment", "read", [attachments, ["name", "datas"]]),
                activity: () => me.create("mail.activity", {res_model_id: 1, res_id: id, summary: word}).then(() => ""),
                "content url": () => me.page(`/web/content/dms.file/${id}/content`).then((r) => r.text),
                "content_file url": () => me.page(`/web/content/dms.file/${id}/content_file`).then((r) => r.text),
                "query url": () => me.page(`/web/content?model=dms.file&id=${id}&field=content&filename_field=name&download=true`).then((r) => r.text + r.headers.get("content-disposition")),
                "wrong token url": () => me.page(`/web/content/dms.file/${id}/content?access_token=wrong`).then((r) => r.text),
                "attachment urls": async () => {
                    let text = "";
                    for (const one of attachments) text += (await me.page(`/web/content/${one}`)).text;
                    return text;
                },
                "portal download": () => me.page(`/my/dms/file/${id}/download`).then((r) => r.text),
                "portal download, wrong token": () => me.page(`/my/dms/file/${id}/download?access_token=x`).then((r) => r.text),
            };
            for (const [how, attempt] of Object.entries(tries)) {
                await check(`R-${who}`, `${who} does not reach a file ${where}: ${how}`, async () => {
                    let value = "";
                    try {
                        value = await attempt();
                    } catch {
                        return true;
                    }
                    return !leaks(value) || value;
                });
            }
        }
        const folder_tries = {
            read: () => me.call("dms.directory", "read", [[board], ["name", "access_token"]]),
            search: () => me.call("dms.directory", "search_read", [[["name", "ilike", word]], ["name"]]),
            tree: () => me.call("dms.file", "search_panel_select_range", ["directory_id"], {enable_counters: true}),
            pull_in: async () => {
                if (!mine) return "";
                await me.call("dms.directory", "write", [[mine], {child_directory_ids: [[4, board]]}]);
                return word;
            },
            page: () => me.page(`/my/dms/directory/${board}`).then((r) => r.text),
            "make a file there": () => w.file(me, board, "x.txt", "x").then(() => word),
            "make a folder there": () => me.create("dms.directory", {name: "x", parent_id: board}).then(() => word),
            "picture": async () => {
                const r = await me.page(`/web/image/dms.file/${picture}/image_1920`);
                return r.bytes.equals(Buffer.from(png, "base64")) ? word : "";
            },
        };
        const probe = (model, path, value) => async () => {
            const domain = [["id", "!=", 0], [`${path}`, "=like", `${value.slice(0, 5)}%`]];
            return (await me.call(model, "search_count", [domain])) ? word : "";
        };
        for (const [model, path] of [
            ["dms.tag", "directory_ids"],
            ["dms.category", "directory_ids"],
            ["dms.storage", "storage_directory_ids"],
            ["dms.storage", "root_directory_ids"],
            ["dms.file", "directory_id"],
            ["dms.file", "directory_id.child_directory_ids"],
            ["dms.directory", "child_directory_ids"],
            ["dms.directory", "parent_id.child_directory_ids"],
        ]) {
            folder_tries[`guess the token through ${model}.${path}`] = probe(model, `${path}.access_token`, token);
        }
        folder_tries["guess names through dms.storage"] = async () =>
            (await me.call("dms.storage", "search_count", [[["storage_file_ids.name", "ilike", word]]])) ? word : "";
        for (const [how, attempt] of Object.entries(folder_tries)) {
            await check(`F-${who}`, `${who} does not reach a closed folder: ${how}`, async () => {
                let value = "";
                try {
                    value = await attempt();
                } catch {
                    return true;
                }
                return !leaks(value) || value;
            });
        }
        mine = null;
    }
    // Without signing in.
    for (const [where, id] of Object.entries(targets)) {
        for (const path of [`/web/content/dms.file/${id}/content`, `/my/dms/file/${id}/download`, `/my/dms/file/${id}/download?access_token=`, `/web/image/dms.file/${id}/image_1920`]) {
            await check("P", `a visitor does not reach a file ${where}: ${path.replace(id, "ID")}`, async () => {
                const page = await s.public.page(path);
                return (!page.text.includes(word) && !page.text.includes(theirs) && page.status < 500) || page.status;
            });
        }
    }
    for (const path of ["/my/dms/file/99999999/download", "/my/dms/directory/99999999", "/my/dms/directory/99999999?access_token=a", "/my/dms/file/99999999/download?access_token=a"]) {
        for (const who of ["public", "portal", "user"]) {
            await check("P", `${who} at a file or folder that is not there: ${path}`, async () => {
                const page = await s[who].page(path);
                return page.status < 500 || page.status;
            });
        }
    }
    await check("P", "portal's own Documents page opens", async () => (await s.portal.page("/my/dms")).status === 200);
    void refused;
    done("rights");
})();
