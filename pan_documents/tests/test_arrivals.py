# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""What a folder does with what comes in by mail."""

import base64
import uuid
from email.message import EmailMessage

from odoo.exceptions import AccessError
from odoo.fields import Command

from .test_share import ShareCase


class TestArrivals(ShareCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        domain = cls.env.company.alias_domain_id
        if not domain:
            domain = cls.env["mail.alias.domain"].create({"name": "example.com"})
            cls.env.company.alias_domain_id = domain
        cls.top.write(
            {
                "alias_name": "team-in",
                "alias_contact": "everyone",
                "alias_process": "files",
            }
        )
        cls.top.alias_id.alias_domain_id = domain
        cls.tag = cls.env["dms.tag"].create({"name": "Mail"})

    def mail(self, sender="Guest <guest@example.com>", files=(), **headers):
        before = self.top.with_context(active_test=False).file_ids
        msg = EmailMessage()
        msg["From"] = sender
        msg["To"] = self.top.alias_email
        msg["Subject"] = headers.get("subject", "Hello/there")
        msg["Message-Id"] = f"<{uuid.uuid4()}@example.com>"
        msg.set_content("Text")
        msg.add_alternative(
            "<p onclick='x()'>Dear all</p><script>alert(1)</script>", subtype="html"
        )
        for name, content in files:
            msg.add_attachment(
                content, maintype="application", subtype="octet-stream", filename=name
            )
        self.env["mail.thread"].message_process(None, msg.as_string())
        self.env.invalidate_all()
        return self.top.file_ids - before

    def test_as_before_without_a_setting(self):
        self.assertFalse(self.mail())
        got = self.mail(files=[("a.txt", b"a")])
        self.assertEqual(got.name, "a.txt")
        self.assertFalse(got.tag_ids or got.activity_ids)

    def test_the_contact_is_the_sender(self):
        self.assertEqual(self.mail(files=[("a.txt", b"a")]).pan_partner_id, self.guest)
        got = self.mail("sh_other@example.com", files=[("b.txt", b"a")])
        self.assertFalse(got.pan_partner_id)

    def test_tags_and_an_activity(self):
        self.top.write(
            {
                "pan_arrival_tag_ids": [Command.set(self.tag.ids)],
                "pan_arrival_activity_type_id": self.env.ref(
                    "mail.mail_activity_data_todo"
                ).id,
                "pan_arrival_user_id": self.other.id,
                "pan_owner_id": self.viewer.id,
            }
        )
        got = self.mail(files=[("a.txt", b"a"), ("b.txt", b"b")])
        self.assertEqual(got.tag_ids, self.tag)
        self.assertEqual(len(got.activity_ids), 2)
        # The one who should do it cannot open it: then the owner.
        self.assertEqual(got.activity_ids.user_id, self.viewer)
        self.assertFalse(self.file.activity_ids or self.file.tag_ids)

    def test_a_mail_without_a_file_is_kept(self):
        self.top.pan_mail_body = True
        got = self.mail()
        self.assertEqual(len(got), 1)
        self.assertTrue(got.name.endswith(".html"))
        text = base64.b64decode(got.content).decode()
        self.assertIn("Dear all", text)
        self.assertIn("guest@example.com", text)
        self.assertNotIn("script", text)
        self.assertNotIn("onclick", text)
        self.assertEqual(self.mail(files=[("a.txt", b"a")]).name, "a.txt")

    def test_who_may_not_mail_there_changes_nothing(self):
        self.top.write({"pan_mail_body": True, "alias_contact": "followers"})
        self.assertFalse(self.mail())

    def test_a_mail_that_makes_a_folder(self):
        self.top.write(
            {
                "alias_process": "directory",
                "pan_arrival_tag_ids": [Command.set(self.tag.ids)],
            }
        )
        self.mail(files=[("a.txt", b"a")])
        got = self.File.search([("name", "=", "a.txt")])
        self.assertEqual(got.directory_id.parent_id, self.top)
        self.assertEqual(got.tag_ids, self.tag)

    def test_only_a_manager_says_so(self):
        with self.assertRaises(AccessError):
            self.top.with_user(self.editor).write({"pan_mail_body": True})
        with self.assertRaises(AccessError):
            self.top.with_user(self.editor).write(
                {"pan_arrival_tag_ids": [Command.set(self.tag.ids)]}
            )
