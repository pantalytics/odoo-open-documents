# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The update fills new columns and tables. Without new statistics PostgreSQL searches
the files slowly until its own maintenance comes by."""

from odoo.tools import SQL
from odoo.tools.sql import table_exists

TABLES = ("dms_directory", "dms_file", "dms_storage", "dms_access_group")


def migrate(cr, version):
    for table in TABLES:
        if table_exists(cr, table):
            cr.execute(SQL("ANALYZE %s", SQL.identifier(table)))
