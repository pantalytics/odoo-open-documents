# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Access groups count who has a user group through another one now, and
    the setup remembers what it made."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["dms.access.group"].search([])._compute_users()
    # Everything the setup makes was made by an earlier version. What is not
    # there any more was deleted since, and stays deleted.
    setup = env["pan.documents.setup"]
    storage = env["dms.storage"].search([("pan_role", "=", "records")], limit=1)
    made = {"storage:company", "storage:records", "group:user", "group:manager"}
    made |= {"folder:company", "folder:inbox", "folder:purchases", "alias:inbox"}
    made |= {f"root:{model}" for model in storage.model_ids.mapped("model")}
    setup._pan_set_made(setup._pan_made() | made)
