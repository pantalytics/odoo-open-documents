# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
def post_init_hook(env):
    """The line of Accounting, and in a new database the bills on Purchases."""
    env["pan.documents.action"]._pan_sync()
    env["pan.documents.setup"]._pan_ensure()
    if env["pan.documents.app"]._pan_is_new():
        action = env.ref("pan_documents_account.action_create_bill")
        line = env["pan.documents.action"].search([("action_id", "=", action.id)])
        folder = env["dms.directory"].search([("pan_role", "=", "purchases")])
        folder.pan_action_ids |= line


def uninstall_hook(env):
    """The files stay the attachments they are. Without this module nobody can say
    who may see those of a bill, so their places in Documents go."""
    app = env["pan.documents.app"].search([("model", "=", "account.journal")])
    storage = env["dms.storage"].search([("pan_role", "=", "records")])
    files = (
        env["dms.file"]
        .with_context(active_test=False)
        .search(
            [("storage_id", "in", storage.ids), ("res_model", "=", "account.journal")]
        )
    )
    files.with_context(dms_file=True).unlink()
    app.write({"enabled": False})
    app.unlink()
    Setup = env["pan.documents.setup"]
    Setup._pan_set_made(Setup._pan_made() - {"app:account.journal"})
    views = [f"button_{m}" for m in ("account_move", "account_journal")]
    data = env["ir.model.data"].search(
        [("module", "=", "pan_documents"), ("name", "in", views)]
    )
    env["ir.ui.view"].browse(data.mapped("res_id")).exists().unlink()
