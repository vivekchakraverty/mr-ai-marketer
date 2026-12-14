"""Turn anchor text in an existing .docx into real hyperlinks.

The Blog Writer Space builds its own Word file, with its own styling and images, before
any links exist. Rebuilding that file from the markdown would lose both. Instead this
finds each link's anchor text in the finished document and wraps it in a hyperlink.

An anchor is linked where it sits wholly inside one text run, the usual case for plain
body text. One that spans formatting changes is skipped and reported, so the caller can
say so. It is never half-linked.
"""
from __future__ import annotations

import copy
from pathlib import Path

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

HYPERLINK_COLOR = "0563C1"


def _paragraphs(doc):
    yield from doc.paragraphs
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from cell.paragraphs


def _link_run(paragraph, run, start: int, end: int, url: str) -> None:
    """Split `run` at [start:end] and wrap the middle in a w:hyperlink."""
    text = run.text
    before, middle, after = text[:start], text[start:end], text[end:]
    r_el = run._r

    def clone(t: str):
        new = copy.deepcopy(r_el)
        for child in list(new):
            if child.tag != qn("w:rPr"):
                new.remove(child)
        t_el = OxmlElement("w:t")
        t_el.text = t
        t_el.set(qn("xml:space"), "preserve")
        new.append(t_el)
        return new

    r_id = paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), r_id)
    mid = clone(middle)
    rpr = mid.find(qn("w:rPr"))
    if rpr is None:
        rpr = OxmlElement("w:rPr")
        mid.insert(0, rpr)
    color = OxmlElement("w:color")
    color.set(qn("w:val"), HYPERLINK_COLOR)
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    rpr.append(color)
    rpr.append(underline)
    link.append(mid)

    if before:
        r_el.addprevious(clone(before))
    r_el.addprevious(link)
    if after:
        r_el.addprevious(clone(after))
    r_el.getparent().remove(r_el)


def add_hyperlinks(docx_path: str | Path, links: list[tuple[str, str]]) -> list[str]:
    """Link the first occurrence of each (anchor, url). Returns the anchors not linked."""
    doc = Document(str(docx_path))
    missed = []
    for anchor, url in links:
        done = False
        for para in _paragraphs(doc):
            if anchor not in para.text:
                continue
            for run in para.runs:
                idx = run.text.find(anchor)
                if idx >= 0:
                    _link_run(para, run, idx, idx + len(anchor), url)
                    done = True
                    break
            if done:
                break
        if not done:
            missed.append(anchor)
    doc.save(str(docx_path))
    return missed
