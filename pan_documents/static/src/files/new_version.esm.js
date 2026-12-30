// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// Uploading a file whose name is in the folder: a second file, or a new version of it.

import "../js/files_in_folder.esm";
import {Component} from "@odoo/owl";
import {Dialog} from "@web/core/dialog/dialog";
import {KanbanController} from "@web/views/kanban/kanban_controller";
import {ListController} from "@web/views/list/list_controller";
import {patch} from "@web/core/utils/patch";
import {useService} from "@web/core/utils/hooks";

export class NewVersionDialog extends Component {
    static template = "pan_documents.NewVersionDialog";
    static components = {Dialog};
    static props = {names: Array, choose: Function, close: Function};

    choose(answer) {
        this.props.choose(answer);
        this.props.close();
    }
}

const asksForVersion = () => ({
    setup() {
        super.setup(...arguments);
        this.panDialog = useService("dialog");
        this.panVersionOf = new Map(); // the file it is a new version of
    },

    async panUpload(files) {
        this.panVersionOf = new Map();
        const folder = files.length && (await this.panFolderToUploadIn());
        if (!folder) {
            return;
        }
        const there = await this.panOrm.searchRead(
            "dms.file",
            [
                ["directory_id", "=", folder],
                ["name", "in", files.map((file) => file.name)],
                ["pan_shortcut_id", "=", false],
            ],
            ["name"]
        );
        if (there.length) {
            const answer = await new Promise((resolve) =>
                this.panDialog.add(
                    NewVersionDialog,
                    {names: there.map(({name}) => name), choose: resolve},
                    {onClose: () => resolve("cancel")}
                )
            );
            if (answer === "cancel") {
                return;
            }
            if (answer === "version") {
                for (const {id, name} of there) {
                    // Two with one name in one go: the second is a second file.
                    this.panVersionOf.set(
                        files.find((file) => file.name === name),
                        id
                    );
                }
            }
        }
        return super.panUpload(files);
    },

    panUploadTo(file) {
        const id = this.panVersionOf.get(file);
        return id
            ? {route: "/pan_documents/new_version", params: {file_id: id}}
            : super.panUploadTo(...arguments);
    },
});

patch(KanbanController.prototype, asksForVersion());
patch(ListController.prototype, asksForVersion());
