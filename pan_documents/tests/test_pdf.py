# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import io

from odoo.exceptions import AccessError, UserError
from odoo.tools.pdf import PdfFileReader, PdfFileWriter

from .common import DocumentsCase


def pdf(*widths, password=None):
    """A page per width, so a test sees which page is where."""
    writer = PdfFileWriter()
    for width in widths:
        writer.addBlankPage(width=width, height=200)
    if password:
        writer.encrypt(password)
    with io.BytesIO() as buffer:
        writer.write(buffer)
        return buffer.getvalue()


class TestPdf(DocumentsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.folder_ = cls.Directory.create(
            {
                "name": "Scans",
                "parent_id": cls.Directory.search([("pan_role", "=", "company")]).id,
            }
        )

    def file(self, name, content, **values):
        return self.File.create(
            dict(
                values,
                name=name,
                directory_id=self.folder_.id,
                content=base64.b64encode(content),
            )
        )

    def pages(self, dms_file):
        reader = PdfFileReader(io.BytesIO(dms_file._pan_bytes()))
        return [
            (int(page.mediaBox.getWidth()), page.get("/Rotate", 0) % 360)
            for page in reader.pages
        ]

    def make(self, files, *plan, **values):
        plan = [{"name": name, "pages": pages} for name, pages in plan]
        return self.File.browse(files.pan_pdf_make(plan, **values))

    def test_split(self):
        tag = self.env["dms.tag"].create({"name": "Scan"})
        partner = self.company()
        source = self.file(
            "all.pdf", pdf(100, 110, 120), tag_ids=tag.ids, pan_partner_id=partner.id
        )
        self.assertEqual(source.pan_pdf_info()[0]["pages"], 3)
        one, two = self.make(
            source,
            ("one", [[source.id, 0, 0]]),
            ("two.pdf", [[source.id, 2, 90], [source.id, 1, 0]]),
        )
        self.assertEqual((one.name, two.name), ("one.pdf", "two.pdf"))
        self.assertEqual(self.pages(one), [(100, 0)])
        self.assertEqual(self.pages(two), [(120, 90), (110, 0)])
        self.assertEqual((one | two).tag_ids, tag)
        self.assertEqual((one | two).pan_partner_id, partner)
        self.assertEqual(one.directory_id, self.folder_)
        self.assertEqual(self.pages(source), [(100, 0), (110, 0), (120, 0)])
        self.assertTrue(source.active)

    def test_merge_and_trash(self):
        a, b = self.file("a.pdf", pdf(100)), self.file("b.pdf", pdf(200, 210))
        made = self.make(
            a | b,
            ("a", [[b.id, 0, 0], [b.id, 1, 0], [a.id, 0, 0]]),
            originals="trash",
        )
        self.assertEqual([page[0] for page in self.pages(made)], [200, 210, 100])
        self.assertNotEqual(made.name, "a.pdf")
        self.assertFalse((a | b).filtered("active"))
        self.assertTrue(all((a | b).mapped("pan_trash_date")))
        with self.assertRaisesRegex(UserError, "in the trash"):
            a.pan_pdf_info()

    def test_same_page_twice_with_another_turn(self):
        source = self.file("a.pdf", pdf(100))
        one, two = self.make(
            source, ("1", [[source.id, 0, 90]]), ("2", [[source.id, 0, 0]])
        )
        self.assertEqual((self.pages(one), self.pages(two)), ([(100, 90)], [(100, 0)]))

    def test_refused(self):
        locked = self.file("locked.pdf", pdf(100, password="x"))
        with self.assertRaisesRegex(UserError, "password"):
            locked.pan_pdf_info()
        signed = self.file("signed.pdf", pdf(100) + b"\n%/ByteRange [0 1 2 3]\n%%EOF")
        with self.assertRaisesRegex(UserError, "signed"):
            signed.pan_pdf_info()
        broken = self.file("broken.pdf", b"%PDF-1.4 nothing")
        with self.assertRaises(UserError):
            broken.pan_pdf_info()
        with self.assertRaises(UserError):
            self.file("a.txt", b"text").pan_pdf_info()
        good = self.file("good.pdf", pdf(100))
        for pages in ([], [[good.id, 1, 0]], [[good.id, -1, 0]], [[good.id, 0, 45]]):
            with self.assertRaises(UserError):
                self.make(good, ("x", pages))

    def test_pages_of_another_file(self):
        mine, other = self.file("a.pdf", pdf(100)), self.file("b.pdf", pdf(200))
        with self.assertRaises(AccessError):
            self.make(mine, ("x", [[other.id, 0, 0]]))

    def test_only_for_goes_along(self):
        board = self.env["dms.access.group"].create({"name": "Board"})
        closed = self.file("a.pdf", pdf(100), pan_access_group_ids=board.ids)
        made = self.make(closed, ("x", [[closed.id, 0, 0]]))
        self.assertEqual(made.pan_access_group_ids, board)
        opened = self.file("b.pdf", pdf(100))
        with self.assertRaises(UserError):
            self.make(closed | opened, ("x", [[closed.id, 0, 0], [opened.id, 0, 0]]))
        user = self.user("clerk", "base.group_user,dms.group_dms_user")
        with self.assertRaises(AccessError):
            closed.with_user(user).pan_pdf_info()
