"""Markdown to HTML, and the pages an HTML website gets.

Raw HTML inside the markdown is escaped, not passed through. The text usually comes from a
language model, and a page on the user's own domain is the last place to run whatever script
tag it produced.
"""
from __future__ import annotations

import json
import re
import unicodedata
from html import escape
from pathlib import Path
from typing import Callable

from markdown_it import MarkdownIt

from ..services import share_links
from .errors import PublishError

IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}

LIST_START = "<!-- mr-ai-marketer:posts -->"
LIST_END = "<!-- /mr-ai-marketer:posts -->"

_md = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])


def slugify(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:80].strip("-")


def local_image(url: str) -> Path | None:
    """The file behind one of this app's own /outputs images, or None for anything else."""
    if not url.startswith("/outputs/"):
        return None
    path = share_links.path_from_outputs_url(url)
    if path is None or path.suffix.lower() not in IMAGE_TYPES:
        raise PublishError(f"The image {url} is no longer on this computer. Remove it or pick another.")
    return path


def strip_title(markdown: str, title: str) -> str:
    """Drop a leading `# Title` that repeats the title the page already shows."""
    match = re.match(r"\s*#\s+(.+?)\s*#*\s*(?:\n|$)", markdown)
    if match and match.group(1).strip().casefold() == title.strip().casefold():
        return markdown[match.end() :]
    return markdown


def body_html(markdown: str, title: str, place_image: Callable[[Path, str], str]) -> str:
    """Render the post, handing every local image to `place_image` for its public address."""
    tokens = _md.parse(strip_title(markdown, title))
    for token in tokens:
        for child in token.children or []:
            if child.type != "image":
                continue
            src = str(child.attrs.get("src", ""))
            path = local_image(src)
            if path is not None:
                child.attrs["src"] = place_image(path, child.content)
            child.attrs["loading"] = "lazy"
    return _md.renderer.render(tokens, _md.options, {})


def plain_excerpt(markdown: str, title: str, limit: int = 160) -> str:
    """The first real sentences, for the description tag, when the user wrote none."""
    tokens = _md.parse(strip_title(markdown, title))
    for index, token in enumerate(tokens):
        if token.type != "inline" or tokens[index - 1].type != "paragraph_open":
            continue
        text = "".join(
            " " if c.type in ("softbreak", "hardbreak") else c.content
            for c in token.children or []
            if c.type in ("text", "code_inline", "softbreak", "hardbreak")
        ).strip()
        if text:
            return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(",.;:") + "…"
    return ""


_STYLE = """
:root{color-scheme:light dark}
body{margin:0;font:18px/1.7 system-ui,-apple-system,"Segoe UI",sans-serif;color:#222;background:#fff}
main{max-width:720px;margin:0 auto;padding:32px 20px 64px}
h1{font-size:2.1em;line-height:1.2;margin:.4em 0 .3em}h2,h3{line-height:1.3;margin:1.6em 0 .4em}
a{color:#0b57d0}time,.back{color:#666;font-size:.85em}
img{max-width:100%;height:auto;border-radius:8px}
pre{overflow:auto;padding:14px;background:#f4f4f4;border-radius:8px;font-size:.85em}
blockquote{margin:1em 0;padding-left:16px;border-left:3px solid #ccc;color:#555}
table{border-collapse:collapse;display:block;overflow-x:auto}th,td{border:1px solid #ccc;padding:6px 10px}
@media(prefers-color-scheme:dark){body{color:#e6e6e6;background:#161616}a{color:#8ab4f8}
time,.back,blockquote{color:#aaa}pre{background:#242424}th,td,blockquote{border-color:#444}}
""".strip()

DEFAULT_TEMPLATE = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{{{title}}}} | {{{{site_name}}}}</title>
<meta name="description" content="{{{{description}}}}">
<link rel="canonical" href="{{{{url}}}}">
<meta property="og:type" content="article">
<meta property="og:title" content="{{{{title}}}}">
<meta property="og:description" content="{{{{description}}}}">
<meta property="og:url" content="{{{{url}}}}">
<meta property="og:image" content="{{{{cover_url}}}}">
<style>
{_STYLE}
</style>
</head>
<body>
<main>
<a class="back" href="{{{{blog_url}}}}">{{{{site_name}}}}</a>
<h1>{{{{title}}}}</h1>
<time datetime="{{{{date_iso}}}}">{{{{date}}}}</time>
{{{{cover}}}}
{{{{content}}}}
</main>
</body>
</html>
"""

PLACEHOLDERS = (
    "title", "content", "description", "date", "date_iso", "url", "blog_url", "site_name", "cover", "cover_url", "tags",
)


def check_template(template: str) -> None:
    missing = [name for name in ("title", "content") if f"{{{{{name}}}}}" not in template]
    if missing:
        raise PublishError("Your page template is missing " + " and ".join(f"{{{{{m}}}}}" for m in missing) + ".")


def post_marker(post_id: str) -> str:
    """Stamped into every page so a retry can recognise its own work, and so the app never
    overwrites a page it did not make."""
    return f"<!-- mr-ai-marketer:post:{post_id} -->"


def page_html(template: str, values: dict[str, str], post_id: str) -> str:
    """`content` and `cover` arrive as HTML; everything else is plain text and is escaped."""
    if not values.get("cover_url"):
        template = re.sub(r'[ \t]*<meta property="og:image" content="\{\{cover_url\}\}">\r?\n?', "", template)
    ready = {k: v if k in ("content", "cover") else escape(v, quote=True) for k, v in values.items()}
    # One pass, so a post that happens to contain "{{title}}" is left as written.
    page = re.sub(r"\{\{(\w+)\}\}", lambda m: ready.get(m.group(1), m.group(0)), template)
    return page.rstrip() + "\n" + post_marker(post_id) + "\n"


def list_html(entries: list[dict]) -> str:
    items = []
    for entry in entries:
        excerpt = f"<p>{escape(entry['excerpt'])}</p>" if entry.get("excerpt") else ""
        items.append(
            f'<article class="mraim-post"><h2><a href="{escape(entry["slug"], quote=True)}.html">'
            f'{escape(entry["title"])}</a></h2>'
            f'<time datetime="{escape(entry["date"], quote=True)}">{escape(entry["date_text"])}</time>{excerpt}</article>'
        )
    return LIST_START + "\n" + "\n".join(items) + "\n" + LIST_END


def index_page(site_name: str, entries: list[dict]) -> str:
    name = escape(site_name)
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{name}: blog</title>\n<style>\n{_STYLE}\n</style>\n</head>\n<body>\n<main>\n<h1>{name}</h1>\n"
        f"{list_html(entries)}\n</main>\n</body>\n</html>\n"
    )


def starter_page(site_name: str) -> str:
    name = escape(site_name)
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<title>New page</title>\n<meta name="description" content="">\n<style>\n{_STYLE}\n</style>\n</head>\n'
        f'<body>\n<main>\n<a class="back" href="/">{name}</a>\n<h1>New page</h1>\n<p>Write something here.</p>\n'
        "</main>\n</body>\n</html>\n"
    )


def update_index(existing: str, entries: list[dict]) -> str | None:
    """Replace the list between our two comments, touching nothing else.

    None when the page has no such place: it is the user's own page, so it is left alone.
    """
    start = existing.find(LIST_START)
    end = existing.find(LIST_END, start)
    if start < 0 or end < 0:
        return None
    return existing[:start] + list_html(entries) + existing[end + len(LIST_END) :]


def parse_manifest(raw: bytes | None, path: str) -> list[dict]:
    if raw is None:
        return []
    try:
        entries = json.loads(raw.decode("utf-8"))
        if not isinstance(entries, list) or any(
            not isinstance(e, dict) or not {"id", "slug", "title", "date", "date_text"} <= e.keys() for e in entries
        ):
            raise ValueError("unexpected shape")
        return entries
    except ValueError as err:
        raise PublishError(
            f"{path} on your site has been changed and can no longer be read, so nothing was published. "
            "Fix or delete that file; deleting it starts the list of posts again."
        ) from err
