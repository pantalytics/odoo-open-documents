// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// Delete, on files and folders of Documents, is Move to Trash. What is in the trash can
// be restored or deleted permanently.

import {FormController} from "@web/views/form/form_controller";
import {KanbanController} from "@web/views/kanban/kanban_controller";
import {ListController} from "@web/views/list/list_controller";
import {_t} from "@web/core/l10n/translation";
import {patch} from "@web/core/utils/patch";
import {useService} from "@web/core/utils/hooks";

const MODELS = ["dms.file", "dms.directory"];

const withTrash = (form) => ({
    setup() {
        super.setup(...arguments);
        if (MODELS.includes(this.props.resModel)) {
            this.panOrm = useService("orm");
            this.panNotification = useService("notification");
        }
    },

    get panInTrash() {
        const {root} = this.model;
        const records = form ? [root] : root.selection || [];
        return (
            records.length > 0 && records.every((record) => record.data.pan_trash_date)
        );
    },

    async panOnChosen(method, said) {
        const {root} = this.model;
        const ids = form ? [root.resId] : await root.getResIds(true);
        await this.panOrm.call(this.props.resModel, method, [ids]);
        this.panNotification.add(said, {type: "success"});
        if (form) {
            this.env.config.historyBack();
        } else {
            await this.env.searchModel._notify();
        }
    },

    getStaticActionMenuItems() {
        const items = super.getStaticActionMenuItems(...arguments);
        if (!MODELS.includes(this.props.resModel) || !items.delete) {
            return items;
        }
        const when = (item, inTrash) => {
            const before = item.isAvailable || (() => true);
            return {
                ...item,
                isAvailable: () => before() && this.panInTrash === inTrash,
            };
        };
        for (const name of ["archive", "unarchive", "duplicate"]) {
            if (items[name]) {
                items[name] = when(items[name], false);
            }
        }
        // A folder is not archived: it is there, or in the trash.
        if (this.props.resModel === "dms.directory") {
            delete items.archive;
            delete items.unarchive;
        }
        const {delete: forGood} = items;
        items.delete = when({...forGood, description: _t("Delete Permanently")}, true);
        items.panTrash = when(
            {
                ...forGood,
                description: _t("Move to Trash"),
                callback: () =>
                    this.panOnChosen("action_pan_trash", _t("Moved to the trash.")),
            },
            false
        );
        items.panRestore = when(
            {
                ...forGood,
                sequence: 45,
                icon: "fa fa-undo",
                class: "",
                description: _t("Restore"),
                callback: () => this.panOnChosen("action_pan_restore", _t("Restored.")),
            },
            true
        );
        return items;
    },
});

patch(FormController.prototype, withTrash(true));
patch(KanbanController.prototype, withTrash(false));
patch(ListController.prototype, withTrash(false));
