// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// Files and folders by JSON-RPC: names, moving, deleting, archiving, locks, sizes, numbers.
const {RUN, check, done, refused, b64, upload, withCsrf} = require("./lib.cjs");
const {world} = require("./people.cjs");

(async () => {
    const w = await world();
    const {admin, sessions: s} = w;
    await withCsrf(s.user);
    await withCsrf(s.plain);
    const folder = (session, name, parent_id, more = {}) => session.create("dms.directory", {name: `${name} ${RUN}`, parent_id, ...more});
    const top = await folder(s.user, "Top", w.company);
    const names = async (id, context = {}) => (await admin.call("dms.file", "search_read", [[["directory_id", "=", id]], ["name"]], {context})).map((f) => f.name).sort();
    const send = async (session, id, files) => {
        const res = await upload(session, id, files);
        return res.status === 200 ? JSON.parse(await res.text()) : [{status: res.status}];
    };

    // Upload
    await check("U01", "twenty files at once", async () => {
        const id = await folder(s.user, "Twenty", top);
        const said = await send(s.user, id, [...Array(20)].map((_, i) => [`${i}.txt`, `${i}`]));
        return said.every((x) => x.id) && (await names(id)).length === 20;
    });
    await check("U02", "a second scan.pdf is numbered, in one upload and in a later one", async () => {
        const id = await folder(s.user, "Scans", top);
        await send(s.user, id, [["scan.pdf", "1"], ["scan.pdf", "2"]]);
        await send(s.user, id, [["scan.pdf", "3"]]);
        const got = (await names(id)).join();
        return got === "scan(1).pdf,scan(2).pdf,scan.pdf" || got;
    });
    for (const [id, name] of [["U03", ".env"], ["U04", "no extension"], ["U05", "a.tar.gz"], ["U06", "x.🎉"], ["U07", `${"é".repeat(400)}.docx`], ["U08", "a".repeat(260)], ["U09", "  spaces  .txt "], ["U10", "CON.exe"], ["U11", "שלום.pdf"], ["U12", "<img src=x onerror=alert(1)>.html"], ["U13", "../../etc/passwd"]]) {
        await check(id, `a file named ${name.slice(0, 30)}`, async () => {
            const [said] = await send(s.user, top, [[name, "x"]]);
            return Boolean(said.id) || said;
        });
    }
    await check("U14", "an empty file goes in and downloads empty", async () => {
        const [said] = await send(s.user, top, [["empty.csv", ""]]);
        const page = await s.user.page(`/web/content?id=${said.id}&field=content&model=dms.file&filename_field=name&download=true`);
        return (page.status === 200 && page.bytes.length === 0) || [said, page.status];
    });
    await check("U15", "26 MB is refused with the limit in the message", async () => {
        const [said] = await send(s.user, top, [["big.bin", Buffer.alloc(26 * 1024 * 1024, 1)]]);
        return /25 MB/.test(said.error) || said;
    });
    await check("U16", "200 MB is refused and Odoo stays up", async () => {
        const said = await send(s.user, top, [["huge.bin", Buffer.alloc(200e6, 1)]]).catch((e) => [{error: String(e)}]);
        const up = (await s.user.call("dms.file", "search_count", [[["name", "=", "huge.bin"]]])) === 0;
        return (up && Boolean(said[0].error || said[0].status === 413)) || said;
    });
    await check("U17", "24 MB goes in and comes out the same", async () => {
        const bytes = Buffer.alloc(24 * 1024 * 1024, 7);
        const [said] = await send(s.user, top, [["ok.bin", bytes]]);
        const page = await s.user.page(`/web/content/dms.file/${said.id}/content`);
        return page.bytes.equals(bytes);
    });
    await check("U18", "one bad file in an upload does not stop the others", async () => {
        const id = await folder(s.user, "Mixed", top);
        const said = await send(s.user, id, [["a.txt", "a"], ["big.bin", Buffer.alloc(26 * 1024 * 1024, 1)], ["b.txt", "b"]]);
        const got = (await names(id)).join();
        return (got === "a.txt,b.txt" && Boolean(said[1].error)) || [got, said];
    });
    await check("U19", "someone without Documents cannot upload", async () => {
        const [said] = await send(s.plain, top, [["no.txt", "x"]]);
        return Boolean(said.error) || said;
    });
    await check("U20", "an upload into a folder that was just deleted says so", async () => {
        const id = await folder(s.user, "Deleted", top);
        await admin.call("dms.directory", "unlink", [[id]]);
        const [said] = await send(s.user, id, [["x.txt", "x"]]);
        return Boolean(said.error) || said;
    });
    await check("U21", "a forbidden extension is refused, also in capitals", async () => {
        await admin.call("ir.config_parameter", "set_param", ["dms.forbidden_extensions", "exe, bat"]);
        const said = await send(s.user, top, [["virus.EXE", "x"], ["ok.txt", "x"]]);
        await admin.call("ir.config_parameter", "set_param", ["dms.forbidden_extensions", ""]);
        return (Boolean(said[0].error) && Boolean(said[1].id)) || said;
    });
    await check("U22", "ten uploads at the same moment all arrive, each with its own name", async () => {
        const id = await folder(s.user, "Rush", top);
        await Promise.all([...Array(10)].map(() => send(s.user, id, [["photo.jpg", "x"]])));
        const got = await names(id);
        return new Set(got).size === 10 || got;
    });

    // Folders
    const a = await folder(s.user, "A", top);
    const b = await folder(s.user, "B", a);
    const c = await folder(s.user, "C", b);
    for (const [id, what, to] of [["D01", "itself", a], ["D02", "its own subfolder", c]]) {
        await check(id, `a folder does not move into ${what}`, async () => {
            const said = await refused(s.user.call("dms.directory", "write", [[a], {parent_id: to}]));
            return /recursi/i.test(said) || said;
        });
    }
    await check("D03", "forty folders deep, with a file at the bottom", async () => {
        let at = top;
        for (let i = 0; i < 40; i++) at = await folder(s.user, `Level ${"x".repeat(60)}`, at);
        const id = await w.file(s.user, at, "deep.txt", "deep");
        const [row] = await s.user.call("dms.file", "read", [[id], ["path_names"]]);
        return row.path_names.split("/").length === 43 || row.path_names.split("/").length;
    });
    for (const [id, name, ok] of [["D04", "", false], ["D05", "   ", null], ["D06", "a/b", false], ["D07", `${"n".repeat(500)}`, null], ["D08", `<script>alert(1)</script`, null], ["D09", "🎉 שלום", true]]) {
        await check(id, `a folder named ${JSON.stringify(name.slice(0, 20))} is made or refused in plain words`, async () => {
            const said = await refused(s.user.create("dms.directory", {name, parent_id: top}));
            return ok === true ? !said : !said || !/Traceback|psycopg|Errno/.test(said) || said;
        });
    }
    await check("D10", "two folders with one name in one folder are refused", async () => {
        const said = await refused(folder(s.user, "A", top));
        return /same name/.test(said) || said;
    });
    await check("D11", "a user cannot delete, a manager deletes a folder with everything in it", async () => {
        const id = await folder(s.user, "Full", top);
        const sub = await folder(s.user, "In", id);
        const file = await w.file(s.user, sub, "x.txt", "x");
        await s.user.call("dms.file", "action_archive", [[file]]);
        const no = await refused(s.user.call("dms.directory", "unlink", [[id]]));
        await s.manager.call("dms.directory", "unlink", [[id]]);
        const files = await admin.call("dms.file", "search_count", [[["id", "=", file], ["active", "in", [true, false]]]]);
        const folders = await admin.call("dms.directory", "search_count", [[["id", "in", [id, sub]]]]);
        return (Boolean(no) && files === 0 && folders === 0) || [no, files, folders];
    });
    await check("D12", "archive and restore a file, as a user", async () => {
        const id = await w.file(s.user, top, "trash.txt", "x");
        await s.user.call("dms.file", "action_archive", [[id]]);
        const away = !(await names(top)).includes("trash.txt");
        await s.user.call("dms.file", "action_unarchive", [[id]]);
        return (away && (await names(top)).includes("trash.txt")) || away;
    });
    await check("D13", "a file restored next to a new one of the same name gets a number", async () => {
        const id = await w.file(s.user, top, "back.txt", "old");
        await s.user.call("dms.file", "action_archive", [[id]]);
        await w.file(s.user, top, "back.txt", "new");
        await s.user.call("dms.file", "action_unarchive", [[id]]);
        const got = (await names(top)).filter((n) => n.startsWith("back")).sort().join();
        return got === "back(1).txt,back.txt" || got;
    });
    await check("D14", "copying a file keeps the text and changes the name", async () => {
        const id = await w.file(s.user, top, "copy.txt", "same");
        const [copy] = [].concat(await s.user.call("dms.file", "copy", [[id]]));
        const [row] = await s.user.call("dms.file", "read", [[copy], ["name", "content"]]);
        return (row.name !== "copy.txt" && row.content === b64("same")) || row;
    });
    await check("D15", "moving a file next to one of the same name is refused in words", async () => {
        const id = await w.file(s.user, a, "twin.txt", "1");
        await w.file(s.user, b, "twin.txt", "2");
        const said = await refused(s.user.call("dms.file", "write", [[id], {directory_id: b}]));
        return /same name/.test(said) || said;
    });

    // Locks
    await check("K01", "a locked file is closed for others: change, archive, delete", async () => {
        const id = await w.file(s.user, top, "locked.txt", "x");
        await s.user.call("dms.file", "lock", [[id]]);
        const said = [];
        for (const [method, args] of [["write", [{content: b64("y")}]], ["action_archive", []], ["unlink", []], ["unlock", []]]) {
            said.push(Boolean(await refused(s.manager.call("dms.file", method, [[id], ...args]))));
        }
        await s.user.call("dms.file", "unlock", [[id]]);
        const after = await refused(s.manager.call("dms.file", "write", [[id], {name: "free.txt"}]));
        return (said.every(Boolean) && !after) || [said, after];
    });

    // Content that is wrong
    await check("X01", "a broken picture and a broken PDF go in", async () => {
        const said = await send(s.user, top, [["broken.png", Buffer.from("89504e470d0a1a0a00", "hex")], ["broken.pdf", "%PDF-1.7 nothing"], ["broken.jpg", Buffer.from("ffd8ffe000", "hex")], ["bomb.svg", "<svg><script>1</script>"]]);
        return said.every((x) => x.id) || said;
    });
    await check("X02", "a link that is no web address is refused", async () => {
        const said = await refused(s.user.create("dms.file", {name: "bad", directory_id: top, pan_url: "javascript:alert(1)"}));
        return /http/.test(said) || said;
    });
    await check("X03", "a file about a record that is deleted later still opens", async () => {
        const partner = await admin.create("res.partner", {name: `Ref ${RUN}`});
        const id = await w.file(s.user, top, "about.txt", "x", {pan_record_ref: `res.partner,${partner}`});
        await admin.call("res.partner", "unlink", [[partner]]);
        const [row] = await s.user.call("dms.file", "web_read", [[id]], {specification: {name: {}, pan_record_ref: {fields: {display_name: {}}}}});
        return row.name === "about.txt" || row;
    });
    await check("X04", "the name of a record one may not see is not shown on a file", async () => {
        const project = await admin.create("project.project", {name: `Quiet ${RUN}`, privacy_visibility: "followers"});
        const id = await w.file(admin, top, "ref.txt", "x", {pan_record_ref: `project.project,${project}`});
        await admin.call("dms.file", "write", [[id], {pan_company_id: false}]);
        const got = JSON.stringify(await s.user.call("dms.file", "web_read", [[id]], {specification: {name: {}, pan_record_ref: {fields: {display_name: {}}}}}));
        return !got.includes("Quiet") || got;
    });

    // Numbers
    await check("N01", "5000 files: opening, searching and counting stay under two seconds", async () => {
        const id = await folder(s.user, "Archive", top);
        for (let k = 0; k < 10; k++) {
            await admin.call("dms.file", "create", [[...Array(500)].map((_, i) => ({name: `invoice ${RUN} ${k * 500 + i}.txt`, directory_id: id, content: b64("x")}))], {context: {tracking_disable: true}});
        }
        const took = {};
        const time = async (what, f) => {
            const from = Date.now();
            const value = await f();
            took[what] = Date.now() - from;
            return value;
        };
        const spec = {name: {}, icon_url: {}, permission_write: {}, permission_unlink: {}, tag_ids: {fields: {display_name: {}}}, is_locked: {}};
        await time("open", () => s.user.call("dms.file", "web_search_read", [], {domain: [["directory_id", "=", id]], specification: spec, limit: 80}));
        const found = await time("search", () => s.user.call("dms.file", "web_search_read", [], {domain: [["name", "ilike", `${RUN} 4321`]], specification: spec, limit: 80}));
        await time("tree", () => s.user.call("dms.file", "search_panel_select_range", ["directory_id"], {enable_counters: true, search_domain: [], category_domain: [], filter_domain: []}));
        await time("folder", () => s.user.call("dms.directory", "web_read", [[id]], {specification: {name: {}, human_size: {}, count_total_files: {}}}));
        await time("upload", () => send(s.user, id, [[`invoice ${RUN} 1.txt`, "x"]]));
        console.log(`     ms: ${JSON.stringify(took)}`);
        return (found.length === 1 && Object.values(took).every((ms) => ms < 2000)) || took;
    });
    await check("N02", "1200 files archived, restored and moved in one go", async () => {
        const from = await folder(s.user, "Many", top);
        const to = await folder(s.user, "Many too", top);
        for (let k = 0; k < 3; k++) {
            await admin.call("dms.file", "create", [[...Array(400)].map((_, i) => ({name: `${k * 400 + i}.txt`, directory_id: from, content: b64("x")}))], {context: {tracking_disable: true}});
        }
        const ids = await admin.call("dms.file", "search", [[["directory_id", "=", from]]]);
        await s.manager.call("dms.file", "action_archive", [ids]);
        await s.manager.call("dms.file", "action_unarchive", [ids]);
        await s.manager.call("dms.file", "write", [ids, {directory_id: to}]);
        return (await admin.call("dms.file", "search_count", [[["directory_id", "=", to]]])) === 1200;
    });
    done("folders");
})();
