// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// The people and folders the checks work with. Made once per run, with names of their own.
const {RUN, Session, b64} = require("./lib.cjs");

async function ref(admin, xmlid) {
    const [module, name] = xmlid.split(".");
    const [row] = await admin.call("ir.model.data", "search_read", [
        [["module", "=", module], ["name", "=", name]],
        ["res_id"],
    ]);
    return row.res_id;
}

async function user(admin, login, groups, vals = {}) {
    const group_ids = [];
    for (const group of groups) {
        group_ids.push(await ref(admin, group));
    }
    const name = `${login}-${RUN}`;
    const id = await admin.create("res.users", {
        name,
        login: name,
        odoobot_state: "disabled",
        email: `${name}@example.com`,
        password: name,
        group_ids: [[6, 0, group_ids]],
        ...vals,
    }, {no_reset_password: true});
    return {id, login: name};
}

async function world() {
    const admin = await new Session().login("admin");
    const [me] = await admin.call("res.users", "search_read", [[["login", "=", "admin"]], ["company_id"]]);
    const here = me.company_id[0];
    const there = await admin.create("res.company", {name: `Elsewhere ${RUN}`});
    await admin.call("res.users", "write", [[me.id], {company_ids: [[4, there]]}]);
    const only = (company) => ({company_id: company, company_ids: [[6, 0, [company]]]});
    const people = {
        manager: await user(admin, "manager", ["base.group_user", "dms.group_dms_manager"], only(here)),
        user: await user(admin, "user", ["base.group_user", "dms.group_dms_user"], only(here)),
        plain: await user(admin, "plain", ["base.group_user"], only(here)),
        elsewhere: await user(admin, "elsewhere", ["base.group_user", "dms.group_dms_user"], only(there)),
        portal: await user(admin, "portal", ["base.group_portal"], only(here)),
    };
    const sessions = {admin, public: new Session()};
    for (const [key, one] of Object.entries(people)) {
        sessions[key] = await new Session().login(one.login);
    }
    const [company] = await admin.call("dms.directory", "search", [[["pan_role", "=", "company"]]]);
    const [inbox] = await admin.call("dms.directory", "search", [[["pan_role", "=", "inbox"]]]);
    const file = (session, folder, name, text, more = {}) =>
        session.create("dms.file", {name, directory_id: folder, content: b64(text), ...more});
    return {admin, here, there, people, sessions, company, inbox, file};
}

module.exports = {ref, user, world};
