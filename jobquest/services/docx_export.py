"""Export a cover letter as a clean .docx: name and contact line on top, left-aligned body (never justified)."""

from __future__ import annotations

import io
import re
from datetime import date

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor

MUTED = RGBColor(0x55, 0x55, 0x55)


def _long_date(d: date) -> str:
    return f"{d:%B} {d.day}, {d.year}"  # "December 8, 2026" (no zero padding, works on Windows)


def cover_letter_docx(content: str, contact: dict, company: str, today: date | None = None) -> bytes:
    document = docx.Document()
    for section in document.sections:
        section.top_margin = section.bottom_margin = Inches(1)
        section.left_margin = section.right_margin = Inches(1)
    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    normal.paragraph_format.space_after = Pt(10)
    normal.paragraph_format.line_spacing = 1.15

    def paragraph(text: str, *, size: float | None = None, bold: bool = False, color: RGBColor | None = None,
                  space_after: float | None = None) -> None:  # fmt: skip
        p = document.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        lines = text.split("\n")
        for i, line in enumerate(lines):
            run = p.add_run(line)
            run.bold = bold
            if size:
                run.font.size = Pt(size)
            if color is not None:
                run.font.color.rgb = color
            if i < len(lines) - 1:
                run.add_break()
        if space_after is not None:
            p.paragraph_format.space_after = Pt(space_after)

    if contact.get("name"):
        paragraph(contact["name"], size=18, bold=True, space_after=2)
    details = [contact.get("location"), contact.get("phone"), contact.get("email"), *(contact.get("links") or [])]
    contact_line = "  ·  ".join(d.strip() for d in details if d and d.strip())
    if contact_line:
        paragraph(contact_line, size=10, color=MUTED, space_after=20)
    paragraph(_long_date(today or date.today()), space_after=14)
    if company:
        paragraph(company, space_after=14)
    for block in re.split(r"\n\s*\n", content.strip()):
        if block.strip():
            paragraph(block.strip())

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def letter_filename(company: str, title: str) -> str:
    raw = f"Cover Letter - {company} - {title}".strip(" -")
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", raw)
    return re.sub(r"\s+", " ", safe)[:120].strip() + ".docx"
