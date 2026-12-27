# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The stored content of a file is not open to everyone.

A file made from an attachment that was public (the picture of a product) took that
over, and stayed public in whatever folder it went to.
"""


def migrate(cr, version):
    cr.execute(
        """
        UPDATE ir_attachment SET public = false
         WHERE public AND res_field IS NOT NULL
           AND res_model IN ('dms.file', 'pan.documents.version')
        """
    )
