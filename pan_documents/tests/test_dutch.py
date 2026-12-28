# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re
from datetime import timedelta

import polib
from lxml import etree

from odoo import fields, http
from odoo.exceptions import UserError, ValidationError
from odoo.modules import Manifest
from odoo.tests import HttpCase, new_test_user
from odoo.tools import file_path, html2plaintext
from odoo.tools.translate import TranslationModuleReader

from .. import own_texts
from ..models.dms_words import words
from .common import DocumentsCase
from .test_links import LinkCase, token_of

ENGLISH = re.compile(
    r"\b(the|you|your|files?|directory|directories|folders?|size|last|update|"
    r"documents|search|name|element\(s\)|not)\b",
    re.I,
)
SHIPPED = {
    "Company",
    "Inbox",
    "Purchases",
    "Customers",
    "Projects",
    "Sales",
    "Work Orders",
}


def speak_dutch(env):
    env["res.lang"]._activate_lang("nl_NL")
    modules = ["base", "mail", "portal", "web", "pan_documents"]
    env["ir.module.module"].search([("name", "in", modules)])._update_translations(
        ["nl_NL"]
    )
    env.invalidate_all()


def of_others(kind, name):
    """What another app puts on every model with activities or messages, and the name of a model on a web form. Their
    own translation has it."""
    fields = ("__activity_calendar_event_id", "__activity_main_partner_id")
    return str(name).endswith((*fields, "__rating_ids")) or kind.endswith(
        "website_form_label"
    )


def placeholders(text):
    return sorted(re.findall(r"%\(\w+\)s|%s|\{\{.*?\}\}|t-out=\"[^\"]*\"", text))


def po(folder):
    return polib.pofile(file_path(f"pan_documents/{folder}/nl.po"))


class TestDutchComplete(DocumentsCase):
    def test_every_string_of_ours_has_dutch(self):
        """A new label, error or mail without Dutch stops here. Add it to i18n/nl.po."""
        dutch = {e.msgid: e for e in po("i18n") if not e.obsolete}
        missing = set()
        for _module, _type, kind, name, source, *_rest in TranslationModuleReader(
            self.env.cr, modules=["pan_documents"]
        ):
            if of_others(kind, name):
                continue
            entry = dutch.get(source)
            if not entry or not entry.msgstr or entry.fuzzy:
                missing.add(source)
        self.assertFalse(missing)

    def test_dutch_keeps_the_placeholders(self):
        for folder in ("i18n", "i18n_extra"):
            for entry in po(folder):
                self.assertEqual(
                    placeholders(entry.msgid), placeholders(entry.msgstr), entry.msgid
                )

    def test_our_screens_and_mails_have_dutch_as_they_are_shipped(self):
        """From the files, not from a database in which somebody changed one: a Dutch
        file made from such a database leaves out what we ship."""
        dutch = {e.msgid: e.msgstr for e in po("i18n")}
        View = self.env["ir.ui.view"]
        found = set()
        for path in Manifest.for_addon("pan_documents")["data"]:
            if not path.endswith(".xml"):
                continue
            tree = etree.parse(file_path(f"pan_documents/{path}"))
            for field in tree.iterfind(".//field[@name='body_html']"):
                shipped = (field.text or "") + "".join(
                    etree.tostring(node, encoding="unicode") for node in field
                )
                found.add(shipped.lstrip("\n"))
            for field in tree.iterfind(".//field[@name='arch']"):
                arch = etree.tostring(field, encoding="unicode")
                found.update(View._fields["arch_db"].get_trans_terms(arch))
        self.assertIn("Stop Sharing", found)
        self.assertFalse({text for text in found if not dutch.get(text)})

    def test_dutch_for_dms_still_fits(self):
        """What we translate in the screens of dms is still there, word for word."""
        speak_dutch(self.env)
        for entry in po("i18n_extra"):
            for place, _line in entry.occurrences:
                kind, where, xml_id = (place.split(":", 2) + [""])[:3]
                if kind not in ("model", "model_terms"):
                    continue
                record = self.env.ref(xml_id, raise_if_not_found=False)
                self.assertTrue(record, f"{xml_id} is gone")
                name = where.split(",")[1]
                if kind == "model_terms":
                    terms = record._fields[name].get_trans_terms(record[name])
                    self.assertIn(entry.msgid, terms, xml_id)

    def test_dms_still_says_it_like_this(self):
        """The errors of dms we have Dutch for: see models/dms_words.py."""
        said = {
            row[4]
            for row in TranslationModuleReader(self.env.cr, modules=["dms"])
            if row[1] == "code"
        }
        size = self.env["dms.file"]._get_binary_max_size()
        said = {text.replace("%s MB", f"{size} MB") for text in said}
        self.assertFalse(set(words(self.env(context={"lang": "en_US"}))) - said)


class TestDutchForTheReader(LinkCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        speak_dutch(cls.env)
        cls.dutch = cls.env(context={"lang": "nl_NL"})

    def test_the_screens_of_a_file_and_a_folder(self):
        """Of the texts dms and we have on them, none is left in English."""
        english = {
            entry.msgid
            for folder in ("i18n", "i18n_extra")
            for entry in po(folder)
            if entry.msgid != entry.msgstr
        }
        for model in ("dms.file", "dms.directory", "dms.storage", "dms.access.group"):
            Model = self.env[model].with_env(self.dutch)
            for view_type in ("form", "list", "search"):
                arch = etree.fromstring(Model.get_view(view_type=view_type)["arch"])
                seen = {
                    node.get(name)
                    for node in arch.iter(etree.Element)
                    for name in ("string", "placeholder", "confirm", "title")
                }
                # The name Odoo gives a search view it makes itself.
                seen.discard(Model._description)
                self.assertFalse(seen & english, (model, view_type))
            labels = {f["string"] for f in Model.fields_get([], ["string"]).values()}
            self.assertNotIn("Directory", labels)
            self.assertNotIn("Owner", labels)

    def test_how_many_files_and_folders(self):
        folder = self.shared
        for env, titles in (
            (self.env(context={"lang": "en_US"}), ("1 Files", "2 Subdirectories")),
            (self.dutch, ("1 bestanden", "2 submappen")),
        ):
            one = folder.with_env(env)
            self.assertEqual(
                (one.count_files_title, one.count_directories_title), titles
            )

    def test_an_error_of_dms(self):
        dutch = self.shared.with_env(self.dutch)
        with self.assertRaisesRegex(ValidationError, "type bestand is niet toegest"):
            self.env["ir.config_parameter"].set_param("dms.forbidden_extensions", "exe")
            dutch.env["dms.file"].create(
                {"name": "a.exe", "directory_id": dutch.id, "content": "eA=="}
            )
        with self.assertRaisesRegex(ValidationError, "moet in een andere map staan"):
            dutch.parent_id = False
        other = self.Directory.search([("pan_role", "=", "customers")])
        with self.assertRaisesRegex(UserError, "naar een andere opslag"):
            dutch.parent_id = other
        with self.assertRaisesRegex(ValidationError, "has to have a parent"):
            self.shared.with_context(lang="en_US").parent_id = False

    def test_copies(self):
        dutch = self.dutch
        category = self.env["dms.category"].create({"name": "Pay", "code": "P"})
        copy = category.with_env(dutch).copy()
        self.assertEqual((copy.name, copy.code), ("Pay (kopie)", "P (kopie)"))
        group = self.shared.group_ids.with_env(dutch).copy()
        self.assertEqual(group.name, "Every colleague (kopie)")
        self.shared.code = "S"
        self.assertEqual(self.shared.with_env(dutch).copy().code, "S (kopie)")

    def test_a_shared_folder_is_mailed_in_the_language_of_who_gets_it(self):
        customers = self.env["res.partner"].create(
            [
                {"name": "Anna", "email": "a@example.com", "lang": "nl_NL"},
                {"name": "Bob", "email": "b@example.com", "lang": "en_US"},
            ]
        )
        self.shared.access_token = "share"
        self.env["wizard.dms.share"].create(
            {
                "res_model": "dms.directory",
                "res_id": self.shared.id,
                "partner_ids": [(6, 0, customers.ids)],
            }
        ).action_send_mail()
        for customer, text in zip(customers, ("Beste Anna", "Dear Bob"), strict=True):
            message = self.env["mail.message"].search(
                [("partner_ids", "in", customer.ids)], order="id desc", limit=1
            )
            self.assertIn(text, html2plaintext(message.body))

    def test_an_ended_link(self):
        user = new_test_user(self.env, "ended", groups="dms.group_dms_manager")
        yesterday = fields.Date.today() - timedelta(days=1)
        self.shared.write({"access_token": "x", "pan_link_until": yesterday})
        shared = self.shared.with_user(user).with_context(lang="nl_NL")
        self.assertIn("Deze link is geëindigd op", shared.access_warning)


class TestDutchForTheOffice(LinkCase):
    """The name of a folder and a note are one text for everybody."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        speak_dutch(cls.env)

    def office(self, lang):
        self.env["res.users"].search([("share", "=", False)]).lang = lang

    def forget(self):
        """As on a database without the app."""
        for model in ("dms.directory", "dms.storage", "dms.access.group"):
            self.env[model].search([("pan_role", "!=", False)]).pan_role = False
        self.setup._pan_set_made(set())

    def names(self, model):
        return set(self.env[model].search([("pan_role", "!=", False)]).mapped("name"))

    def test_folders_made_in_dutch(self):
        self.office("nl_NL")
        self.forget()
        for group in self.env["dms.access.group"].search([]):
            group.name = f"Old {group.id}"
        self.setup._pan_ensure()
        self.assertEqual(
            self.names("dms.directory"),
            {
                "Bedrijf",
                "Inbox",
                "Inkoop",
                "Klanten",
                "Projecten",
                "Verkoop",
                "Werkbonnen",
            },
        )
        self.assertEqual(self.names("dms.storage"), {"Bedrijf", "Klanten en projecten"})
        self.assertEqual(self.folder("inbox").parent_id, self.folder("company"))

    def test_folders_that_are_there_keep_their_name(self):
        self.office("nl_NL")
        self.setup._pan_ensure()
        self.assertEqual(self.names("dms.directory"), SHIPPED)

    def test_a_folder_made_later_goes_with_the_ones_there(self):
        """Sales is installed after the update to Dutch."""
        self.office("nl_NL")
        self.folder("sales").pan_role = False
        self.setup._pan_set_made(self.setup._pan_made() - {"root:sale.order"})
        self.setup._pan_ensure()
        self.assertEqual(self.folder("sales").name, "Sales(1)")

    def test_access_groups_have_a_name_per_language(self):
        user, manager = self.env["dms.access.group"].search(
            [("pan_role", "!=", False)], order="pan_role desc"
        )
        self.assertEqual((user.pan_role, manager.pan_role), ("user", "manager"))
        manager.name = "Archivists"
        self.setup._pan_ensure()
        self.assertEqual(user.with_context(lang="nl_NL").name, "Documentengebruiker")
        self.assertEqual(user.with_context(lang="en_US").name, "Documents user")
        self.assertEqual(manager.with_context(lang="nl_NL").name, "Archivists")

    def test_a_button_made_later_has_dutch(self):
        view = self.env.ref("pan_documents.button_res_partner")
        view.unlink()
        self.setup._pan_set_made(self.setup._pan_made() - {"button:res.partner"})
        self.setup._pan_ensure()
        view = self.env.ref("pan_documents.button_res_partner")
        arch = view.with_context(lang="nl_NL").arch_db
        self.assertIn('string="Documenten"', arch)
        self.assertIn('string="Documents"', view.with_context(lang="en_US").arch_db)

    def test_notes(self):
        self.office("nl_NL")
        self.shared.access_token = "x"
        self.shared.with_context(lang="en_US").group_ids = False
        self.assertIn("Link beëindigd", self.shared.message_ids[:1].body)
        self.env["ir.config_parameter"].set_param("dms.forbidden_extensions", "exe")
        partner = self.company()
        partner.with_context(lang="en_US").message_post(
            body="x", attachments=[("tool.exe", b"x")]
        )
        notes = " ".join(partner.message_ids.mapped("body"))
        self.assertIn(
            "Niet in Documenten: tool.exe (dit type bestand is niet toegestaan)", notes
        )

    def test_a_name_somebody_gave_stays(self):
        group = self.env.ref("dms.group_dms_user")
        other = self.env.ref("dms.group_dms_manager")
        for one in (group, other):
            self.env.cr.execute(
                "UPDATE res_groups SET name = name - 'nl_NL' WHERE id = %s", [one.id]
            )
        self.env.invalidate_all()
        group.with_context(lang="en_US").name = "Archive"
        own_texts.keep(self.env)
        speak_dutch(self.env)
        self.assertEqual(group.with_context(lang="nl_NL").name, "Archive")
        self.assertEqual(other.with_context(lang="nl_NL").name, "Beheerder")


class TestDutchPages(LinkCase, HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        speak_dutch(cls.env)
        if "website" in cls.env:
            # A website speaks the languages it is given.
            dutch = cls.env["res.lang"]._lang_get("nl_NL")
            cls.env["website"].search([]).language_ids += dutch

    def test_the_page_of_a_link_is_in_the_language_of_the_visitor(self):
        for folder in (self.shared, self.open_sub):
            folder.name = "Offertes"
            folder.file_ids.name = "Offerte.txt"
            path = f"/my/dms/directory/{folder.id}?access_token="
            path += token_of(folder.get_portal_url())
            self.env.flush_all()
            for lang, title in (("nl_NL", "Grootte"), ("en_US", "Size")):
                page = self.url_open(path, cookies={"frontend_lang": lang}).text
                self.assertIn(title, page)
                if lang == "nl_NL":
                    main = etree.HTML(page).find(".//main")
                    text = html2plaintext(
                        etree.tostring(main, encoding="unicode"),
                        include_references=False,
                    )
                    self.assertNotRegex(text, ENGLISH)
            folder.name = folder.id

    def test_uploading_says_what_is_wrong_in_dutch(self):
        self.env["ir.config_parameter"].set_param("dms.forbidden_extensions", "exe")
        user = new_test_user(
            self.env, "dutch_user", groups="dms.group_dms_user", lang="nl_NL"
        )
        plain = new_test_user(
            self.env, "dutch_plain", groups="base.group_user", lang="nl_NL"
        )
        for login, name, answer in (
            (user.login, "a.exe", "Dit type bestand is niet toegestaan."),
            (plain.login, "a.txt", "Je mag hier geen bestand uploaden."),
        ):
            self.authenticate(login, login)
            response = self.url_open(
                "/web/binary/upload_dms_file",
                data={
                    "directory_id": self.folder("purchases").id,
                    "csrf_token": http.Request.csrf_token(self),
                },
                files={"ufile": (name, b"x")},
            )
            self.assertEqual(response.json()[0]["error"], answer)

    def test_the_scripts_have_dutch(self):
        answer = self.url_open("/web/webclient/translations?lang=nl_NL").json()
        ours, of_dms = (
            {m["id"]: m["string"] for m in answer["modules"][name]["messages"]}
            for name in ("pan_documents", "dms")
        )
        self.assertIn("Kies eerst een map.", ours.values())
        # Under dms itself: Accounting has another Dutch word for it.
        self.assertEqual(of_dms["Upload"], "Uploaden")
