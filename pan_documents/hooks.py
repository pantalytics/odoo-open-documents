# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).


def post_init_hook(env):
    """Storages, folders, access groups and the mail alias.

    The same call runs on every registry load (`pan.documents.setup`'s
    `_register_hook`), so an app installed later (Sales, Project) gets its
    folder and its Documents button then.
    """
    env["pan.documents.setup"].sudo()._pan_ensure()
