# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Documents Pro",
    "summary": "Folders and files for the whole company, and a folder per customer, project and order",
    "version": "19.0.1.11.0",
    "category": "Productivity/Documents",
    "author": "Pantalytics",
    "website": "https://github.com/pantalytics/odoo-open-documents",
    "description": """
<h3>Open source and community</h3>
<p>Open Documents is open source (LGPL-3). Discuss, report issues and contribute on GitHub:</p>
<ul>
<li><a href="https://github.com/pantalytics/odoo-open-documents" target="_blank">Repository</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-documents/issues" target="_blank">Issues</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-documents/discussions" target="_blank">Discussions</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-documents/pulls" target="_blank">Pull requests</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-documents/blob/19.0/CONTRIBUTING.md" target="_blank">CONTRIBUTING.md</a></li>
</ul>
""",
    "license": "LGPL-3",
    "depends": ["dms", "mail"],
    "data": [
        "security/ir.model.access.csv",
        "security/share_rules.xml",
        "data/share_mail.xml",
        "data/request_data.xml",
        "data/ir_cron.xml",
        "views/pan_documents_app_views.xml",
        "views/pan_documents_action_views.xml",
        "wizards/pan_documents_wizard_views.xml",
        "views/menus.xml",
        "views/dms_directory_views.xml",
        "views/dms_file_views.xml",
        "views/dms_storage_views.xml",
        "views/files_views.xml",
        "views/portal_templates.xml",
        "views/share_views.xml",
        "views/share_portal.xml",
        "views/request_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "pan_documents/static/src/js/files_in_folder.esm.js",
            "pan_documents/static/src/files/*",
            "pan_documents/static/src/pdf_pages/*",
            "pan_documents/static/src/file_actions/*",
            "pan_documents/static/src/chatter/*",
        ],
    },
    "pre_init_hook": "pre_init_hook",
    "post_init_hook": "post_init_hook",
    "uninstall_hook": "uninstall_hook",
    "installable": True,
    "application": True,
}
