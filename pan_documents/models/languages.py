# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""A screen and an error are for one reader and in their language. The name of a folder
and a note in the chatter are one text for everybody: that of the office."""

from collections import Counter


def office(env):
    """`env` in the language most colleagues use."""
    colleagues = env["res.users"].sudo().search([("share", "=", False)])
    langs = Counter(user.lang or "en_US" for user in colleagues)
    lang = langs.most_common(1)[0][0] if langs else "en_US"
    return env(context={**env.context, "lang": lang})
