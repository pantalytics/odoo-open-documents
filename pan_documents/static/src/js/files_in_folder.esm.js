// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// New and Upload work in the folder chosen in the folder tree.

import "@dms/js/views/file_kanban_view.esm";
import "@dms/js/views/file_list_view.esm";
import {KanbanController} from "@web/views/kanban/kanban_controller";
import {ListController} from "@web/views/list/list_controller";
import {_t} from "@web/core/l10n/translation";
import {patch} from "@web/core/utils/patch";
import {session} from "@web/session";
import {useService} from "@web/core/utils/hooks";

const PARENT = {"dms.file": "directory_id", "dms.directory": "parent_id"};

// The folder the screen shows: chosen in the tree, or the one a Documents button opened.
export function chosenFolder({resModel, domain}) {
    const found = (domain || []).filter(
        (item) => Array.isArray(item) && item[0] === PARENT[resModel]
    );
    const chosen = found.find(
        ([, operator, value]) =>
            ["=", "child_of"].includes(operator) && Number.isInteger(value)
    );
    const opened = found.find(
        ([, operator, value]) => operator === "in" && value.length === 1
    );
    return chosen ? chosen[2] : opened && opened[2][0];
}

const filesInFolder = () => ({
    setup() {
        super.setup(...arguments);
        this.panUi = useService("ui");
    },

    async createRecord() {
        const folder = PARENT[this.props.resModel] && chosenFolder(this.props);
        if (!folder) {
            return super.createRecord(...arguments);
        }
        const parent = PARENT[this.props.resModel];
        return this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: this.props.resModel,
            views: [[false, "form"]],
            context: {...this.props.context, [`default_${parent}`]: folder},
        });
    },

    panUploadFolder() {
        const folder = chosenFolder(this.props);
        if (!folder) {
            this.notification.add(_t("Choose a folder first."), {type: "danger"});
        }
        return folder;
    },

    // An input of our own: on a phone the button is in a menu, which takes dms's
    // input with it when it closes.
    uploadDocument() {
        if (this.props.resModel !== "dms.file") {
            return super.uploadDocument(...arguments);
        }
        if (!this.panUploadFolder()) {
            return;
        }
        const input = document.createElement("input");
        input.type = "file";
        input.multiple = true;
        input.className = "d-none";
        input.addEventListener("change", () => {
            input.remove();
            this.panUpload([...input.files]);
        });
        input.addEventListener("cancel", () => input.remove());
        document.body.append(input);
        input.click();
    },

    // Files that were dropped.
    async onChangeFileInput() {
        if (this.props.resModel !== "dms.file") {
            return super.onChangeFileInput(...arguments);
        }
        const files = [...this.fileInput.el.files];
        this.fileInput.el.value = "";
        return this.panUpload(files);
    },

    async panFolderToUploadIn() {
        return this.panUploadFolder();
    },

    // One by one: a file that fails is named, and the others go on.
    async panUpload(files) {
        const folder = files.length && (await this.panFolderToUploadIn());
        if (!folder) {
            return;
        }
        const problems = new Map(); // what went wrong, with the names
        this.panUi.block({message: _t("Uploading...")});
        try {
            for (const file of files) {
                const problem = await this.panUploadOne(file, folder);
                if (problem) {
                    problems.set(problem, [...(problems.get(problem) || []), file.name]);
                }
            }
        } finally {
            this.panUi.unblock();
        }
        // One message for each: a lost connection would fill the screen.
        for (const [problem, names] of problems) {
            const more = names.length > 10 ? ` (+${names.length - 10})` : "";
            this.notification.add(problem, {
                title: names.slice(0, 10).join(", ") + more,
                type: "danger",
                sticky: true,
            });
        }
        // Where the user is, with the new files and counts.
        await this.env.searchModel._notify();
    },

    panUploadTo(file, folder) {
        return {route: "/web/binary/upload_dms_file", params: {directory_id: folder}};
    },

    // What went wrong, or nothing.
    async panUploadOne(file, folder) {
        const limits = [
            session.pan_documents_max_mb,
            Math.floor((session.max_file_upload_size || 0) / 1024 / 1024),
        ].filter((limit) => limit > 0);
        const max = Math.min(...limits);
        if (file.size > max * 1024 * 1024) {
            return _t("The maximum upload size is %s MB.", max);
        }
        const {route, params} = this.panUploadTo(file, folder);
        try {
            const answer = await this.http.post(
                route,
                {csrf_token: odoo.csrf_token, ufile: [file], ...params},
                "text"
            );
            return JSON.parse(answer)[0].error;
        } catch {
            return _t("Not uploaded. Check your connection and try again.");
        }
    },
});

patch(KanbanController.prototype, filesInFolder());
patch(ListController.prototype, filesInFolder());
