# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Documents Pro",
    "summary": "Folders and files for the whole company, and a folder per customer, project and order",
    "version": "19.0.1.10.0",
    "category": "Productivity/Documents",
    "author": "Pantalytics",
    "website": "https://github.com/pantalytics/odoo-open-documents",
    "license": "LGPL-3",
    "depends": ["dms", "mail"],
    "data": [
        "security/ir.model.access.csv",
        "security/share_rules.xml",
        "data/share_mail.xml",
        "data/request_data.xml",
        "views/menus.xml",
        "views/dms_directory_views.xml",
        "views/dms_file_views.xml",
        "views/dms_storage_views.xml",
        "views/portal_templates.xml",
        "views/share_views.xml",
        "views/share_portal.xml",
        "views/request_views.xml",
    ],
    "assets": {
        "web.assets_backend": ["pan_documents/static/src/js/files_in_folder.esm.js"],
    },
    "pre_init_hook": "pre_init_hook",
    "post_init_hook": "post_init_hook",
    "uninstall_hook": "uninstall_hook",
    "installable": True,
    "application": True,
}
