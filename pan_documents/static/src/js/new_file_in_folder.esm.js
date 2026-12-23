// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// New on the files opens a file in the folder chosen in the folder tree, as Upload does.

import {KanbanController} from "@web/views/kanban/kanban_controller";
import {ListController} from "@web/views/list/list_controller";
import {patch} from "@web/core/utils/patch";

const newFileInFolder = () => ({
    async createRecord() {
        const chosen =
            this.props.resModel === "dms.file" &&
            (this.props.domain || []).find(
                (item) =>
                    Array.isArray(item) &&
                    item[0] === "directory_id" &&
                    ["=", "child_of"].includes(item[1]) &&
                    Number.isInteger(item[2])
            );
        if (!chosen) {
            return super.createRecord(...arguments);
        }
        return this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: "dms.file",
            views: [[false, "form"]],
            context: {...this.props.context, default_directory_id: chosen[2]},
        });
    },
});

patch(KanbanController.prototype, newFileInFolder());
patch(ListController.prototype, newFileInFolder());
