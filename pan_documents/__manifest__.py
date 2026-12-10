# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Documents Pro",
    "summary": "One place for every file: a folder per customer, project and order filled from the chatter, files by mail, access that follows the record",
    "version": "19.0.1.1.0",
    "category": "Productivity/Documents",
    "author": "Pantalytics",
    "website": "https://github.com/pantalytics/odoo-open-documents",
    "license": "LGPL-3",
    "depends": ["dms", "mail"],
    "data": [
        "views/dms_storage_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
}
