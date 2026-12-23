// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// Shared by the end-to-end checks: sessions over HTTP, data of their own, pass/fail lines.
const BASE = process.env.BASE || "http://127.0.0.1:8123";
const RUN = process.env.RUN || Date.now().toString(36);

class Session {
    constructor() {
        this.cookies = {};
    }
    async fetch(path, options = {}) {
        const headers = {
            cookie: Object.entries(this.cookies).map(([k, v]) => `${k}=${v}`).join("; "),
            ...(options.headers || {}),
        };
        const url = path.startsWith("http") ? path : BASE + path;
        const res = await fetch(url, {redirect: "manual", ...options, headers});
        for (const line of res.headers.getSetCookie()) {
            const [pair] = line.split(";");
            const at = pair.indexOf("=");
            this.cookies[pair.slice(0, at)] = pair.slice(at + 1);
        }
        return res;
    }
    async json(path, params) {
        const res = await this.fetch(path, {
            method: "POST",
            headers: {"content-type": "application/json"},
            body: JSON.stringify({jsonrpc: "2.0", method: "call", params}),
        });
        const body = await res.json();
        if (body.error) {
            const error = new Error(body.error.data?.message || body.error.message);
            error.type = body.error.data?.name;
            throw error;
        }
        return body.result;
    }
    call(model, method, args = [], kwargs = {}) {
        return this.json(`/web/dataset/call_kw/${model}/${method}`, {model, method, args, kwargs});
    }
    async create(model, vals, context) {
        const [id] = await this.call(model, "create", [[vals]], context ? {context} : {});
        return id;
    }
    async login(login, password = login) {
        await this.fetch("/web/login");
        const db = process.env.DB || "documents";
        await this.json("/web/session/authenticate", {db, login, password});
        this.login_name = login;
        return this;
    }
    // Follows redirects, gives {status, text, url}.
    async page(path) {
        let url = path;
        for (let i = 0; i < 8; i++) {
            const res = await this.fetch(url);
            const to = res.headers.get("location");
            if (res.status < 300 || res.status > 399 || !to) {
                const bytes = Buffer.from(await res.arrayBuffer());
                return {status: res.status, bytes, text: bytes.toString(), url, headers: res.headers};
            }
            url = to;
        }
        throw new Error(`redirect loop at ${path}`);
    }
}

const results = [];
async function check(id, what, test) {
    // ONLY=M01: one scenario, when it does not need the ones before it.
    if (process.env.ONLY && process.env.ONLY !== id) return;
    try {
        const said = await test();
        const ok = said === true || said === undefined;
        results.push(ok);
        console.log(`${ok ? "PASS" : "FAIL"} ${id} ${what}${ok ? "" : ` | ${JSON.stringify(said)?.slice(0, 300)}`}`);
    } catch (error) {
        results.push(false);
        console.log(`FAIL ${id} ${what} | ${String(error.message || error).split("\n").slice(0, 3).join(" ").slice(0, 300)}`);
    }
}
function done(name) {
    const failed = results.filter((ok) => !ok).length;
    console.log(`${name}: ${results.length - failed} passed, ${failed} failed`);
    process.exitCode = failed ? 1 : 0;
}
// The message of the refusal, or false when it was allowed.
async function refused(promise) {
    try {
        await promise;
        return false;
    } catch (error) {
        return error.message || true;
    }
}
const b64 = (text) => Buffer.from(text).toString("base64");
const upload = (session, folder, files) => {
    const form = new FormData();
    form.append("directory_id", String(folder));
    form.append("csrf_token", session.csrf || "");
    for (const [name, bytes] of files) {
        form.append("ufile", new Blob([bytes]), name);
    }
    return session.fetch("/web/binary/upload_dms_file", {method: "POST", body: form});
};
// The CSRF token of a signed-in colleague, as the web client has it.
async function withCsrf(session) {
    const page = await session.page("/odoo");
    session.csrf = page.text.match(/csrf_token: "([^"]+)"/)[1];
    return session;
}

// The browser is not the server: ask until it is so, or five seconds.
async function until(test) {
    for (let i = 0; i < 50; i++) {
        if (await test()) return true;
        await new Promise((resolve) => setTimeout(resolve, 100));
    }
    return test();
}

module.exports = {until, BASE, RUN, Session, check, done, refused, b64, upload, withCsrf};
