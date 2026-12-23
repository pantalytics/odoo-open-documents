# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).


def migrate(cr, version):
    """The owner of what is there already is who made it, not the default
    (the user who runs the upgrade)."""
    for table in ("dms_file", "dms_directory"):
        cr.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS pan_owner_id int4")
        cr.execute(
            f"""
            UPDATE {table} t SET pan_owner_id = u.id FROM res_users u
            WHERE u.id = t.create_uid AND NOT coalesce(u.share, false) AND u.id != 1
              AND t.pan_owner_id IS NULL
            """
        )
