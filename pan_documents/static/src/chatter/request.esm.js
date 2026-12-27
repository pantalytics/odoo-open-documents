// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// Ask somebody for a file that belongs to this record.

import {Chatter} from "@mail/chatter/web_portal/chatter";
import {patch} from "@web/core/utils/patch";
import {session} from "@web/session";
import {useService} from "@web/core/utils/hooks";

patch(Chatter.prototype, {
    setup() {
        super.setup(...arguments);
        this.panAction = useService("action");
    },

    get panMayRequest() {
        const models = session.pan_documents_request_models || [];
        return models.includes(this.state.thread.model);
    },

    onClickPanRequest() {
        const {model, id} = this.state.thread;
        this.panAction.doAction("pan_documents.action_request_for_record", {
            additionalContext: {active_model: model, active_id: id},
        });
    },
});
