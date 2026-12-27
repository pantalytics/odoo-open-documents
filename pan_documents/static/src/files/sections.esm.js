// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// The sections above the folder tree: one of them, or a folder.

import {KanbanController} from "@web/views/kanban/kanban_controller";
import {ListController} from "@web/views/list/list_controller";
import {SearchModel} from "@web/search/search_model";
import {SearchPanel} from "@web/search/search_panel/search_panel";
import {chosenFolder} from "../js/files_in_folder.esm";
import {patch} from "@web/core/utils/patch";

const PARENT = {"dms.file": "directory_id", "dms.directory": "parent_id"};
const SECTION = "pan_section";

patch(SearchModel.prototype, {
    toggleCategoryValue(sectionId, valueId) {
        const parent = PARENT[this.resModel];
        const chosen = this.sections.get(sectionId);
        const pair = [SECTION, parent];
        if (parent && valueId && pair.includes(chosen.fieldName)) {
            for (const category of this.categories) {
                if (category !== chosen && pair.includes(category.fieldName)) {
                    category.activeValueId = false;
                }
            }
        }
        return super.toggleCategoryValue(...arguments);
    },
});

patch(SearchPanel.prototype, {
    // On a phone: one tap each, and once more for everything.
    get panSection() {
        return this.sections.find((section) => section.fieldName === SECTION);
    },

    get panOtherSections() {
        return this.sections.filter((section) => section.fieldName !== SECTION);
    },

    panToggleSection(section, valueId) {
        const chosen = section.activeValueId === valueId ? false : valueId;
        this.env.searchModel.toggleCategoryValue(section.id, chosen);
    },
});

const inMyDrive = () => ({
    get panMyDrive() {
        const {resModel, domain} = this.props;
        return Boolean(
            PARENT[resModel] &&
                !chosenFolder(this.props) &&
                (domain || []).find(
                    (item) =>
                        Array.isArray(item) && item[0] === SECTION && item[2] === "mine"
                )
        );
    },

    panMyDriveFolder() {
        return this.panOrm.call("dms.directory", "pan_my_drive", []);
    },

    panUploadFolder() {
        return this.panMyDrive || super.panUploadFolder(...arguments);
    },

    async panFolderToUploadIn() {
        return this.panMyDrive
            ? this.panMyDriveFolder()
            : super.panFolderToUploadIn(...arguments);
    },

    async createRecord() {
        if (!this.panMyDrive) {
            return super.createRecord(...arguments);
        }
        const {resModel, context} = this.props;
        const folder = await this.panMyDriveFolder();
        return this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: resModel,
            views: [[false, "form"]],
            context: {...context, [`default_${PARENT[resModel]}`]: folder},
        });
    },
});

patch(KanbanController.prototype, inMyDrive());
patch(ListController.prototype, inMyDrive());
