# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).


def migrate(cr, version):
    """The Documents button is for people who have the Documents app.

    In SQL: Sales and Project may not be loaded yet, and a view of theirs
    cannot be written without them.
    """
    cr.execute(
        """
        UPDATE ir_ui_view view
           SET arch_db = replace(
                   view.arch_db::text,
                   'groups=\\"base.group_user\\"',
                   'groups=\\"dms.group_dms_user\\"'
               )::jsonb
          FROM ir_model_data data
         WHERE data.module = 'pan_documents'
           AND data.model = 'ir.ui.view'
           AND data.name IN ('button_res_partner', 'button_project_project',
                             'button_sale_order')
           AND view.id = data.res_id
        """
    )
