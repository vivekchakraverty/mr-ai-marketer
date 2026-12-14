"""Changing the words on a page somebody else designed.

A page is never parsed into a tree and written back out: that would reflow markup, drop odd
attributes and upset scripts nobody asked to touch. Instead this finds where each piece of text
sits in the source and replaces exactly those characters. Everything else stays as it was.
"""
from __future__ import annotations

import re
from html import escape, unescape
from html.parser import HTMLParser

from .errors import PublishError
from .render import LIST_END, LIST_START

_BLOCKS = {
    "h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "blockquote", "figcaption", "caption", "td", "th", "dt", "dd",
    "summary", "button", "label", "div", "section", "article", "header", "footer", "main", "aside", "nav", "form",
}
#: Text in here is not prose, or is laid out by its own whitespace.
_SKIP = {"script", "style", "svg", "template", "noscript", "pre", "textarea", "select"}


class _Finder(HTMLParser):
    def __init__(self, html: str):
        super().__init__(convert_charrefs=False)
        self.lines = [0, *(m.end() for m in re.finditer("\n", html))]
        self.title: tuple[int, int] | None = None
        #: name or property -> (start, end, content) of its tag
        self.metas: dict[str, tuple[int, int, str]] = {}
        self.head_end: int | None = None
        self.blocks: list[tuple[str, int, int]] = []
        self.images: list[tuple[int, int, str, str]] = []
        self._title_start: int | None = None
        self._skipping: list[str] = []
        self._open: list[list] = []  # [tag, where its inside starts, has a block inside]
        self.feed(html)
        self.close()

    def _at(self) -> int:
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_startendtag(self, tag, attrs):
        self._void(tag, dict(attrs))

    def _void(self, tag: str, attrs: dict) -> None:
        start = self._at()
        end = start + len(self.get_starttag_text() or "")
        if tag == "meta":
            name = (attrs.get("name") or attrs.get("property") or "").lower()
            if name:
                self.metas.setdefault(name, (start, end, attrs.get("content") or ""))
        elif tag == "img" and not self._skipping:
            self.images.append((start, end, attrs.get("src") or "", attrs.get("alt") or ""))

    def handle_starttag(self, tag, attrs):
        if tag in ("meta", "img"):
            self._void(tag, dict(attrs))
            return
        inside = self._at() + len(self.get_starttag_text() or "")
        if tag in _SKIP:
            self._skipping.append(tag)
        elif tag == "title" and self.title is None and not self._skipping:
            self._title_start = inside
        elif tag in _BLOCKS and not self._skipping:
            for outer in self._open:
                outer[2] = True
            self._open.append([tag, inside, False])

    def handle_endtag(self, tag):
        at = self._at()
        if tag in _SKIP:
            if tag in self._skipping:
                while self._skipping.pop() != tag:
                    pass
        elif tag == "title" and self._title_start is not None:
            self.title, self._title_start = (self._title_start, at), None
        elif tag == "head" and self.head_end is None:
            self.head_end = at
        elif tag in _BLOCKS and not self._skipping and any(o[0] == tag for o in self._open):
            # Anything opened since and never closed (an unclosed <li>, say) has no certain end.
            clean = self._open[-1][0] == tag
            while self._open[-1][0] != tag:
                self._open.pop()
            _, start, nested = self._open.pop()
            if clean and not nested:
                self.blocks.append((tag, start, at))


def _find(html: str) -> tuple[_Finder, list[tuple[str, int, int]], list[tuple[int, int, str, str]]]:
    found = _Finder(html)
    # The list of posts is rewritten on every publish, so an edit there would not last.
    list_start = html.find(LIST_START)
    list_end = html.find(LIST_END, list_start) if list_start >= 0 else -1

    def ours(start: int, end: int) -> bool:
        return list_end >= 0 and start < list_end and end > list_start

    blocks = [
        (tag, start, end)
        for tag, start, end in found.blocks
        if not ours(start, end) and unescape(re.sub(r"<!--.*?-->|<[^>]*>", "", html[start:end], flags=re.S)).strip()
    ]
    images = [
        image for image in found.images
        if not ours(image[0], image[1]) and not any(s <= image[0] < e for _, s, e in blocks)
    ]
    return found, blocks, images


def _trim(html: str, start: int, end: int) -> tuple[int, int]:
    inner = html[start:end]
    return start + len(inner) - len(inner.lstrip()), end - (len(inner) - len(inner.rstrip()))


def outline(html: str) -> dict:
    """What can be edited, in page order. `rich` text contains tags and is edited as HTML."""
    found, blocks, images = _find(html)
    texts = []
    for tag, start, end in blocks:
        start, end = _trim(html, start, end)
        inner = html[start:end]
        rich = "<" in inner
        texts.append({"tag": tag, "rich": rich, "text": inner if rich else re.sub(r"\s+", " ", unescape(inner))})

    def meta(name: str) -> str:
        return found.metas[name][2] if name in found.metas else ""

    return {
        "title": re.sub(r"\s+", " ", unescape(html[slice(*found.title)])).strip() if found.title else "",
        "description": meta("description"),
        "image": meta("og:image"),
        "texts": texts,
        "images": [{"src": src, "alt": alt} for _, _, src, alt in images],
    }


_VALUE = r"""(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>"']+))?"""


def _attribute(name: str) -> re.Pattern:
    """Group 1 is the tag up to the attribute. Walks whole attributes, so a name that appears
    inside another one's value is not mistaken for it."""
    return re.compile(rf"(<[^\s>/]+(?:\s+[^\s=>/]+{_VALUE})*?\s+){re.escape(name)}{_VALUE}(?=[\s/>])", re.I)


def _with_attribute(tag: str, name: str, value: str) -> str:
    quoted = f'{name}="{escape(value, quote=True)}"'
    changed, count = _attribute(name).subn(lambda m: m.group(1) + quoted, tag, count=1)
    if count:
        return changed
    return re.sub(r"^<[^\s>/]+", lambda m: f"{m.group(0)} {quoted}", tag, count=1)


def apply(
    html: str, *, title: str | None = None, description: str | None = None, image: str | None = None,
    texts: dict[int, str] | None = None, images: dict[int, dict] | None = None,
) -> str:
    """Only what is passed and different changes. Indexes are the ones `outline` gave for this html."""
    found, blocks, pictures = _find(html)
    before = outline(html)
    edits: list[tuple[int, int, str]] = []
    additions: list[str] = []

    if title is not None and title.strip() != before["title"]:
        if found.title:
            edits.append((*found.title, escape(title.strip(), quote=False)))
        else:
            additions.append(f"<title>{escape(title.strip(), quote=False)}</title>")

    def set_meta(name: str, value: str, attribute: str) -> None:
        if name in found.metas:
            start, end, _ = found.metas[name]
            edits.append((start, end, _with_attribute(html[start:end], "content", value)))
        elif value:
            additions.append(f'<meta {attribute}="{name}" content="{escape(value, quote=True)}">')

    if description is not None and description.strip() != before["description"]:
        set_meta("description", description.strip(), "name")
    if image is not None and image.strip() != before["image"]:
        set_meta("og:image", image.strip(), "property")
    # What a shared link shows should keep up, unless the author had given it its own wording.
    for name, new, old in (("og:title", title, before["title"]), ("og:description", description, before["description"])):
        if new is not None and new.strip() != old and name in found.metas and found.metas[name][2] == old:
            set_meta(name, new.strip(), "property")

    for index, text in (texts or {}).items():
        if not 0 <= index < len(blocks):
            raise PublishError("The page changed while it was being edited. Open it again.")
        if text.strip() == before["texts"][index]["text"]:
            continue
        start, end = _trim(html, *blocks[index][1:])
        edits.append((start, end, text.strip() if before["texts"][index]["rich"] else escape(text.strip(), quote=False)))
    for index, values in (images or {}).items():
        if not 0 <= index < len(pictures):
            raise PublishError("The page changed while it was being edited. Open it again.")
        start, end, src, alt = pictures[index]
        tag = html[start:end]
        if values.get("src", src) != src:
            tag = _with_attribute(tag, "src", values["src"])
            # These name other sizes of the old picture, and a browser prefers them to src.
            for name in ("srcset", "sizes"):
                tag = _attribute(name).sub(lambda m: m.group(1).rstrip(), tag, count=1)
        if values.get("alt", alt) != alt:
            tag = _with_attribute(tag, "alt", values["alt"])
        if tag != html[start:end]:
            edits.append((start, end, tag))

    if additions:
        if found.head_end is None:
            raise PublishError("This page has no <head> section to put that in. Edit its HTML instead.")
        edits.append((found.head_end, found.head_end, "".join(line + "\n" for line in additions)))
    for start, end, text in sorted(edits, reverse=True):
        html = html[:start] + text + html[end:]
    return html
