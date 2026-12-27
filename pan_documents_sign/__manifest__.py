# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Documents Pro: Sign",
    "summary": "Send a file for signature, with the signed copy back in its folder",
    "version": "19.0.1.0.0",
    "category": "Productivity",
    "author": "Pantalytics",
    "website": "https://pantalytics.com",
    "license": "LGPL-3",
    "depends": ["pan_documents", "pan_sign"],
    "data": ["data/pan_documents_actions.xml"],
    "post_init_hook": "post_init_hook",
    "auto_install": True,
    "installable": True,
}
