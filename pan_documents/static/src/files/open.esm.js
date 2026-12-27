// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// Opening and previewing a file: it goes to Recent, a shortcut opens its file, and a file
// that Odoo cannot show can be downloaded.

import {BinaryField, binaryField} from "@web/views/fields/binary/binary_field";
import {FileKanbanRecord} from "@dms/js/views/file_kanban_record.esm";
import {FileModel} from "@web/core/file_viewer/file_model";
import {KanbanController} from "@web/views/kanban/kanban_controller";
import {ListController} from "@web/views/list/list_controller";
import {_t} from "@web/core/l10n/translation";
import {download} from "@web/core/network/download";
import {patch} from "@web/core/utils/patch";
import {registry} from "@web/core/registry";
import {useFileViewer} from "@web/core/file_viewer/file_viewer_hook";
import {useService} from "@web/core/utils/hooks";

// What a browser plays, whatever was found out about the content.
const PLAYS = {
    mp4: "video/mp4",
    m4v: "video/mp4",
    webm: "video/webm",
    mkv: "video/x-matroska",
    mp3: "audio/mpeg",
    ogg: "audio/mpeg",
    wav: "audio/mpeg",
    aac: "audio/mpeg",
    m4a: "audio/mpeg",
    flac: "audio/mpeg",
};

// Not an attachment of the mail store: its number is that of another file there.
class DocumentsFile extends FileModel {
    get urlRoute() {
        return this.isImage ? "/web/image" : "/web/content";
    }

    get urlQueryParams() {
        return {
            model: "dms.file",
            id: this.id,
            field: "content",
            filename_field: "name",
        };
    }
}

function fileOf(record) {
    const {name, mimetype} = record.data;
    const extension = (name || "").split(".").pop().toLowerCase();
    return Object.assign(new DocumentsFile(), {
        id: record.resId,
        name,
        filename: name,
        mimetype: PLAYS[extension] || mimetype || "",
    });
}

function usePreview() {
    const viewer = useFileViewer();
    const notification = useService("notification");
    const orm = useService("orm");
    return (record) => {
        const file = fileOf(record);
        if (file.isViewable) {
            orm.silent.call("dms.file", "pan_opened", [[file.id]]);
            viewer.open(file);
            return;
        }
        const close = notification.add(_t("No preview for this type of file."), {
            type: "info",
            buttons: [
                {
                    name: _t("Download"),
                    primary: true,
                    onClick: () => {
                        close();
                        return download({
                            url: "/web/content",
                            data: {...file.urlQueryParams, download: true},
                        });
                    },
                },
            ],
        });
    };
}

patch(FileKanbanRecord.prototype, {
    setup() {
        super.setup();
        this.panPreview = usePreview();
    },

    onGlobalClick(ev) {
        if (
            this.props.record.resModel === "dms.file" &&
            ev.target.closest(".o_kanban_dms_file_preview")
        ) {
            return this.panPreview(this.props.record);
        }
        return super.onGlobalClick(...arguments);
    },
});

const opensOriginal = () => ({
    async openRecord(record) {
        if (this.props.resModel !== "dms.file" || !record.resId) {
            return super.openRecord(...arguments);
        }
        this.panOrm.silent.call("dms.file", "pan_opened", [[record.resId]]);
        if (!record.data.pan_shortcut_id) {
            return super.openRecord(...arguments);
        }
        const action = await this.panOrm.call("dms.file", "action_pan_open_original", [
            [record.resId],
        ]);
        return this.actionService.doAction(action);
    },
});

patch(KanbanController.prototype, opensOriginal());
patch(ListController.prototype, opensOriginal());

// The content in the form, with a preview.
export class PanFileField extends BinaryField {
    static template = "pan_documents.FileField";

    setup() {
        super.setup();
        this.panPreview = usePreview();
    }

    get canPreview() {
        const {record} = this.props;
        return Boolean(record.resId && record.data.content) && fileOf(record).isViewable;
    }
}

registry.category("fields").add("pan_file", {...binaryField, component: PanFileField});
