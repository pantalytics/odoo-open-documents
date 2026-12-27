# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Split, merge, turn and leave out pages of PDFs. The screen sends for each new file
its name and its pages; the originals are never changed."""

import base64
import io

from odoo import models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tools.pdf import OdooPdfFileReader, PdfFileWriter

MAX_RESULTS = 200
MAX_PAGES = 5000


class DmsFile(models.Model):
    _inherit = "dms.file"

    def _pan_pdf_reader(self, content=None):
        """A reader of this file, or an error that says why there is none."""
        self.ensure_one()
        content = self._pan_bytes() if content is None else content
        if self.mimetype != "application/pdf" or not content:
            raise UserError(self.env._("%s is not a PDF.", self.name))
        try:
            reader = OdooPdfFileReader(io.BytesIO(content), strict=False)
            encrypted = reader.isEncrypted
            root = {} if encrypted else reader.trailer["/Root"]
            form = root.get("/AcroForm") or {}
            signed = b"/ByteRange" in content or int(form.get("/SigFlags", 0)) & 1
            if not encrypted:
                reader.getNumPages()
        except Exception as error:  # what a broken file raises is anything
            raise UserError(
                self.env._("%s cannot be read: the PDF is damaged.", self.name)
            ) from error
        if encrypted:
            raise UserError(
                self.env._(
                    "%s is protected with a password. Remove the protection first.",
                    self.name,
                )
            )
        if signed:
            raise UserError(
                self.env._(
                    "%s is signed. A signature is lost when the pages change, so it "
                    "stays as it is.",
                    self.name,
                )
            )
        return reader

    def pan_pdf_info(self):
        """The PDFs and their number of pages, for the screen."""
        self.check_access("read")
        return [
            {
                "id": one.id,
                "name": one.name,
                "stem": one._pan_stem(),
                "pages": one._pan_pdf_reader().getNumPages(),
            }
            for one in self
        ]

    def pan_pdf_make(self, plan, originals="keep"):
        """Make the files of `plan`: [{"name", "pages": [[file id, page, turn]]}],
        with pages from 0 and turn in degrees clockwise. Gives their ids.

        originals: "keep", or "trash" for who may delete them.
        """
        self.check_access("read")
        plan = [part for part in plan or [] if part.get("pages")]
        if not plan:
            raise UserError(self.env._("Choose at least one page."))
        if len(plan) > MAX_RESULTS or sum(len(p["pages"]) for p in plan) > MAX_PAGES:
            raise UserError(
                self.env._(
                    "At most %(files)s files and %(pages)s pages at once.",
                    files=MAX_RESULTS,
                    pages=MAX_PAGES,
                )
            )
        if originals not in ("keep", "trash"):
            raise UserError(self.env._("Keep the originals or move them to the trash."))
        if originals == "trash":
            self._pan_check_may_trash()
        contents = {one.id: one._pan_bytes() for one in self}
        for one in self:
            one._pan_pdf_reader(contents[one.id])
        made = self.browse()
        for part in plan:
            sources = self.browse(dict.fromkeys(int(p[0]) for p in part["pages"]))
            if sources - self:
                raise AccessError(self.env._("These pages are of another file."))
            # A page that is turned stays turned in its reader: a new one each time.
            readers = {one.id: one._pan_pdf_reader(contents[one.id]) for one in sources}
            writer = PdfFileWriter()
            for file_id, number, turn in part["pages"]:
                reader = readers[int(file_id)]
                number, turn = int(number), int(turn or 0) % 360
                if not 0 <= number < reader.getNumPages() or turn % 90:
                    raise UserError(self.env._("This page is not in the PDF."))
                page = reader.getPage(number)
                if turn:
                    page.rotateClockwise(turn)
                writer.addPage(page)
            with io.BytesIO() as buffer:
                writer.write(buffer)
                made |= sources._pan_pdf_result(part.get("name"), buffer.getvalue())
        if originals == "trash":
            self._pan_pdf_put_away()
        return made.ids

    def _pan_pdf_put_away(self):
        """The originals, once their pages are in new files."""
        self.action_pan_trash()

    def _pan_pdf_result(self, name, content):
        """A new file with what its sources say, next to the first of them."""
        first = self[:1]
        sudo = self.sudo()
        only_for = first.sudo().pan_access_group_ids
        if any(one.pan_access_group_ids != only_for for one in sudo):
            raise UserError(
                self.env._(
                    "These files are not for the same people (Only for): they do not "
                    "go into one file."
                )
            )
        if len(sudo.pan_company_id) > 1:
            raise UserError(
                self.env._("Files of different companies do not go into one file.")
            )
        name = self.env["pan.documents.setup"]._pan_clean_name(name, first.name)
        if not name.lower().endswith(".pdf"):
            name += ".pdf"
        refs = {f"{r._name},{r.id}" for r in (f.pan_record_ref for f in sudo) if r}
        values = {
            "tag_ids": [Command.set(self.tag_ids.ids)],
            "category_id": first.category_id.id,
            "pan_partner_id": (
                self.pan_partner_id.id if len(self.pan_partner_id) == 1 else False
            ),
            "pan_owner_id": first.pan_owner_id.id,
            "pan_access_group_ids": [Command.set(only_for.ids)],
        }
        free = self.env["dms.file"].with_context(pan_free_names=True)
        if first.sudo().pan_of_model:
            # In the folder of a journal: an attachment of the bill, as the first.
            record = (first.sudo().pan_of_model, first.sudo().pan_of_id)
            attachment = self.env["ir.attachment"].create(
                {
                    "name": name,
                    "raw": content,
                    "mimetype": "application/pdf",
                    "res_model": record[0],
                    "res_id": record[1],
                }
            )
            made = free.search([("attachment_id", "=", attachment.id)])
            made.write(values)
            return made
        if len(refs) == 1 and first.pan_record_ref:
            values["pan_record_ref"] = refs.pop()
        return free.create(
            dict(
                values,
                name=name,
                directory_id=first.directory_id.id,
                content=base64.b64encode(content),
            )
        )
