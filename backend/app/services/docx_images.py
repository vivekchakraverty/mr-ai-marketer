"""Put the Blog Writer's illustrations into the Word file it already built.

Like docx_links, this edits the Space's finished document rather than rebuilding it, which
would lose its styling. Each picture goes after the first paragraph under its heading, with
its caption beneath in italics and its alt text as the picture's description (what Word and
screen readers read out). A picture whose heading isn't in the document goes at the end.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches

WIDTH = Inches(6)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").casefold()).strip()


def _is_heading(paragraph) -> bool:
    name = (paragraph.style.name if paragraph.style is not None else "") or ""
    return name.startswith("Heading") or name == "Title"


def _set_description(run, alt: str) -> None:
    # python-docx has no API for it; the inline picture's docPr carries the alt text.
    for doc_pr in run._r.iter("{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}docPr"):
        doc_pr.set("descr", alt)
        doc_pr.set("title", alt[:60])


def _anchor_after(doc, heading: str):
    """The paragraph to insert after: the first body paragraph under `heading`, or None."""
    paragraphs = doc.paragraphs
    target = _norm(heading)
    for i, p in enumerate(paragraphs):
        if not target:
            # The opening picture: after the first paragraph of body text.
            if not _is_heading(p) and p.text.strip():
                return p
            continue
        if _is_heading(p) and _norm(p.text) == target:
            for q in paragraphs[i + 1 :]:
                if _is_heading(q):
                    return p
                if q.text.strip():
                    return q
            return p
    return None


def add_images(docx_path: str, images: list[dict]) -> list[str]:
    """Insert each {path, heading, caption, alt}. Returns the headings that weren't found."""
    doc = Document(docx_path)
    missed: list[str] = []
    for img in images:
        anchor = _anchor_after(doc, img.get("heading", ""))
        if anchor is None:
            missed.append(img.get("heading", ""))
        # add_picture only appends, so build at the end and move into place.
        pic = doc.add_paragraph()
        pic.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = pic.add_run()
        run.add_picture(img["path"], width=WIDTH)
        _set_description(run, img.get("alt", ""))
        cap = doc.add_paragraph()
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap_run = cap.add_run(img.get("caption", ""))
        cap_run.italic = True
        if anchor is not None:
            anchor._p.addnext(pic._p)
            pic._p.addnext(cap._p)
    doc.save(docx_path)
    return missed


def replace_image(docx_path: str, old_bytes: bytes, new_path: str, alt: str | None = None, caption: str | None = None) -> bool:
    """Swap one embedded picture's bytes for a redrawn one, and its alt text and caption when
    given. False if the picture wasn't in the file."""
    old = hashlib.sha1(old_bytes).hexdigest()
    doc = Document(docx_path)
    new_bytes = Path(new_path).read_bytes()
    rel_ids = {
        rid
        for rid, rel in doc.part.rels.items()
        if not rel.is_external and rel.target_part.content_type.startswith("image/")
        and hashlib.sha1(rel.target_part.blob).hexdigest() == old
    }
    if not rel_ids:
        return False
    for rid in rel_ids:
        doc.part.rels[rid].target_part._blob = new_bytes
    if alt is not None or caption is not None:
        paragraphs = doc.paragraphs
        for i, p in enumerate(paragraphs):
            embeds = {b.get(_EMBED) for b in p._p.iter(_BLIP)}
            if not embeds & rel_ids:
                continue
            if alt is not None:
                for run in p.runs:
                    _set_description(run, alt)
            nxt = paragraphs[i + 1] if i + 1 < len(paragraphs) else None
            # Only a caption this module wrote: one italic run, no picture of its own.
            if caption is not None and nxt is not None and nxt.runs and all(r.italic for r in nxt.runs) \
                    and not any(True for _ in nxt._p.iter(_BLIP)):
                nxt.runs[0].text = caption
                for r in nxt.runs[1:]:
                    r.text = ""
    doc.save(docx_path)
    return True


_BLIP = "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"
_EMBED = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
