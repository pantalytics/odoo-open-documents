# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Documents Pro: Accounting",
    "summary": "Bills, invoices and bank statements in Documents, and a bill from a file",
    "version": "19.0.1.0.0",
    "category": "Productivity",
    "author": "Pantalytics",
    "website": "https://pantalytics.com",
    "license": "LGPL-3",
    "depends": ["pan_documents", "account"],
    "data": [
        "security/ir.model.access.csv",
        "data/pan_documents_actions.xml",
        "views/account_journal_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "uninstall_hook": "uninstall_hook",
    "auto_install": True,
    "installable": True,
}
