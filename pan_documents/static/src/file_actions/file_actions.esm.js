// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// The actions on the chosen files: in the list, in the cards and on the form.

import {Component, onWillStart, onWillUpdateProps, useState} from "@odoo/owl";
import {Dropdown} from "@web/core/dropdown/dropdown";
import {DropdownItem} from "@web/core/dropdown/dropdown_item";
import {KanbanController} from "@web/views/kanban/kanban_controller";
import {ListController} from "@web/views/list/list_controller";
import {PanPdfPages} from "../pdf_pages/pdf_pages.esm";
import {download} from "@web/core/network/download";
import {patch} from "@web/core/utils/patch";
import {registry} from "@web/core/registry";
import {standardWidgetProps} from "@web/views/widgets/standard_widget_props";
import {useService} from "@web/core/utils/hooks";

export class PanFileActions extends Component {
    static template = "pan_documents.FileActions";
    static components = {Dropdown, DropdownItem};
    static props = {ids: Array, onDone: {type: Function, optional: true}};

    setup() {
        // Not useService: on a phone the menu these are in closes on the choice, and
        // what useService gives a component that is gone never answers.
        this.orm = this.env.services.orm;
        this.action = this.env.services.action;
        this.dialog = useService("dialog");
        this.ui = useService("ui");
        this.state = useState({
            actions: [],
            pdf: false,
            trash: false,
            busy: false,
        });
        onWillStart(() => this.load(this.props.ids));
        onWillUpdateProps((next) => {
            if (String(next.ids) !== String(this.props.ids)) {
                this.load(next.ids);
            }
        });
    }

    async load(ids) {
        this.wanted = String(ids);
        const found = await this.orm.silent.call("dms.file", "pan_file_actions", [ids]);
        // An answer about an earlier choice comes too late.
        if (this.wanted === String(ids)) {
            Object.assign(this.state, found);
        }
    }

    // One at a time: a second click is not a second bill.
    async once(work) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            await work();
        } finally {
            this.state.busy = false;
        }
    }

    run(action) {
        return this.once(() => this.runAction(action));
    }

    async runAction(action) {
        const next = await this.orm.call("dms.file", "pan_run_action", [
            this.props.ids,
            action.id,
        ]);
        if (next && typeof next === "object") {
            await this.action.doAction(next, {onClose: () => this.done()});
        } else {
            await this.done();
        }
    }

    async done() {
        await this.props.onDone?.();
    }

    onDownload() {
        return this.once(() => this.download());
    }

    async download() {
        const ids = this.props.ids;
        await this.orm.call("dms.file", "pan_zip_check", [ids]);
        this.ui.block();
        try {
            await download({url: "/pan_documents/zip", data: {file_ids: ids.join(",")}});
        } finally {
            this.ui.unblock();
        }
    }

    onPdf() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.dialog.add(
            PanPdfPages,
            {ids: this.props.ids, onDone: () => this.done()},
            {onClose: () => (this.state.busy = false)}
        );
    }
}

const withFileActions = () => ({
    get panFileIds() {
        const chosen = this.model.root.selection || [];
        return this.props.resModel === "dms.file" ? chosen.map((r) => r.resId) : [];
    },

    async panFileActionsDone() {
        await this.env.searchModel._notify();
    },
});

for (const Controller of [ListController, KanbanController]) {
    patch(Controller.prototype, withFileActions());
    Controller.components = {...Controller.components, PanFileActions};
}

class PanFileActionsWidget extends Component {
    static template = "pan_documents.FileActionsWidget";
    static components = {PanFileActions};
    static props = {...standardWidgetProps};

    get ids() {
        return this.props.record.resId ? [this.props.record.resId] : [];
    }

    async onDone() {
        await this.props.record.model.load();
    }
}

registry.category("view_widgets").add("pan_file_actions", {
    component: PanFileActionsWidget,
});
