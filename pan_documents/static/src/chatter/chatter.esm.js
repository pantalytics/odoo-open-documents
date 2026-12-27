// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// An attachment goes into Documents, and files from Documents go in a message or
// on the record.

import {AttachmentList} from "@mail/core/common/attachment_list";
import {Chatter} from "@mail/chatter/web_portal/chatter";
import {SelectCreateDialog} from "@web/views/view_dialogs/select_create_dialog";
import {_t} from "@web/core/l10n/translation";
import {patch} from "@web/core/utils/patch";
import {registerComposerAction} from "@mail/core/common/composer_actions";
import {session} from "@web/session";
import {toRaw} from "@odoo/owl";
import {useService} from "@web/core/utils/hooks";

export class PanChooseFiles extends SelectCreateDialog {
    static template = "pan_documents.ChooseFiles";
    static props = {
        ...SelectCreateDialog.props,
        onLinked: {type: Function, optional: true},
    };
    static defaultProps = {
        ...SelectCreateDialog.defaultProps,
        resModel: "dms.file",
        noCreate: true,
    };

    setup() {
        super.setup();
        // What somebody just put in Documents is what they look for.
        this.baseViewProps.orderBy = [{name: "write_date", asc: false}];
    }

    link() {
        this.executeOnceAndClose(() => this.props.onLinked(this.state.resIds));
    }
}

patch(AttachmentList.prototype, {
    setup() {
        super.setup(...arguments);
        this.panAction = useService("action");
    },

    panCanAdd(attachment) {
        return Boolean(
            session.pan_documents_user &&
                !this.env.inComposer &&
                !attachment.uploading &&
                attachment.id > 0
        );
    },

    panAdd(attachment) {
        this.panAction.doAction("pan_documents.action_pan_documents_add", {
            additionalContext: {default_attachment_ids: [attachment.id]},
        });
    },

    getActions(attachment) {
        const actions = super.getActions(...arguments);
        if (this.panCanAdd(attachment)) {
            actions.push({
                label: _t("Add to Documents"),
                icon: "fa fa-folder-open",
                onSelect: () => this.panAdd(attachment),
            });
        }
        return actions;
    },
});

patch(Chatter.prototype, {
    setup() {
        super.setup(...arguments);
        this.panDialog = useService("dialog");
        this.panOrm = useService("orm");
        this.panUser = session.pan_documents_user;
    },

    onClickPanFromDocuments() {
        const thread = this.state.thread;
        this.panDialog.add(PanChooseFiles, {
            title: _t("Add from Documents"),
            onSelected: async (ids) => {
                const made = await this.panOrm.call("dms.file", "pan_attach", [
                    ids,
                    thread.model,
                    thread.id,
                ]);
                this.store.insert(made.store_data);
                await this.load(thread, ["attachments"]);
            },
        });
    },
});

function insertLinks(owner, links) {
    const composer = toRaw(owner.props.composer);
    for (const {name, url} of links) {
        if (owner.editor) {
            const link = document.createElement("a");
            link.href = url;
            link.textContent = name;
            owner.editor.shared.dom.insert(link);
            owner.editor.shared.dom.insert("\u00A0");
            owner.editor.shared.history.addStep();
        } else {
            composer.insertText(`${url} `, composer.composerText.length, {
                moveCursorToEnd: true,
            });
        }
    }
}

const isShown = ({owner}) =>
    session.pan_documents_user &&
    owner.allowUpload &&
    !owner.env.inFrontendPortalChatter;

function chooseFiles({composer: reactive, owner}, what) {
    const composer = toRaw(reactive);
    const orm = owner.env.services.orm;
    const store = owner.env.services["mail.store"];
    const attach = async (ids) => {
        const thread = composer.targetThread;
        const made = await orm.call("dms.file", "pan_attach", [
            ids,
            thread.model,
            thread.id,
            true,
        ]);
        store.insert(made.store_data);
        for (const id of made.ids) {
            composer.attachments.push(store["ir.attachment"].get(id));
        }
    };
    const link = async (ids) =>
        insertLinks(owner, await orm.call("dms.file", "pan_links", [ids]));
    owner.env.services.dialog.add(PanChooseFiles, {
        title: what === "link" ? _t("Insert Link") : _t("Add from Documents"),
        onSelected: what === "link" ? link : attach,
        onLinked: link,
    });
}

registerComposerAction("pan-documents", {
    condition: isShown,
    icon: "fa fa-folder-open",
    name: _t("Add from Documents"),
    onSelected: (action) => chooseFiles(action, "attach"),
    sequence: 25,
});

// On a phone a tap in the window chooses the file, so the choice comes before.
registerComposerAction("pan-documents-link", {
    condition: (action) => isShown(action) && action.owner.ui.isSmall,
    icon: "fa fa-link",
    name: _t("Link from Documents"),
    onSelected: (action) => chooseFiles(action, "link"),
    sequence: 26,
});
