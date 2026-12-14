"""Read any supported design into one DesignSource.

  html    an .html file, or a .zip of a mockup with its CSS, images and fonts
  claude  a Claude Design export (.html or .zip), or a public Claude share link
  url     any other public page holding a mockup (a Netlify preview, a CodePen view, ...)
  figma   a Figma file or frame link, read through the REST API (see figma.py)
"""
from __future__ import annotations

import base64
import hashlib
import io
import ipaddress
import logging
import re
import socket
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

from . import figma, render

log = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 60 * 1024 * 1024
MAX_ZIP_FILES = 600
MAX_ZIP_TOTAL = 150 * 1024 * 1024
MAX_MARKUP_CHARS = 90_000
ASSET_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif", ".ico",
    ".woff", ".woff2", ".ttf", ".otf", ".css", ".js", ".mp4", ".webm", ".json",
}


class SourceError(RuntimeError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass
class DesignSource:
    kind: str  # html | claude | url | figma
    title: str
    markup: str = ""  # condensed HTML for the model (empty for Figma)
    spec: str = ""  # Figma layer spec
    assets: dict[str, bytes] = field(default_factory=dict)  # site-relative path -> bytes
    screenshots: list[tuple[str, bytes]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    origin_url: str = ""


# --------------------------------------------------------------------------- markup


_DATA_IMG = re.compile(r"data:(image/(png|jpe?g|gif|webp|svg\+xml|avif));base64,([A-Za-z0-9+/=\s]+)")
_DATA_OTHER = re.compile(r"data:((?!image/)[\w.+-]+/[\w.+-]+);base64,[A-Za-z0-9+/=\s]{200,}")


def extract_data_images(html: str, assets: dict[str, bytes]) -> str:
    """Move base64 images out of the markup into real files.

    Exports often inline every picture. That bloats the prompt by megabytes, and the
    model can't copy the base64 back out anyway. Each image becomes
    assets/embedded/<hash>.<ext>, and the markup points at it.
    """
    def repl(m: re.Match) -> str:
        sub, b64 = m.group(2), re.sub(r"\s", "", m.group(3))
        try:
            data = base64.b64decode(b64, validate=False)
        except ValueError:
            return m.group(0)
        if len(data) < 600:  # tiny sprites and spacers: not worth a file
            return m.group(0) if len(b64) < 1200 else "data:,"
        ext = {"jpeg": "jpg", "jpg": "jpg", "svg+xml": "svg"}.get(sub, sub)
        path = f"assets/embedded/{hashlib.sha1(data).hexdigest()[:12]}.{ext}"
        assets[path] = data
        return path

    html = _DATA_IMG.sub(repl, html)
    return _DATA_OTHER.sub(lambda m: f"data:{m.group(1)};base64,(omitted)", html)


def condense(html: str) -> tuple[str, bool]:
    """Shrink markup for the prompt without losing design information."""
    html = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    # Script bodies are behaviour, not design. Long ones (bundles, frameworks) go entirely;
    # short inline ones stay, since a menu toggle is worth keeping.
    def script(m: re.Match) -> str:
        attrs, body = m.group(1), m.group(2)
        if len(body) > 1500:
            return f"<script{attrs}>/* {len(body)} chars of script omitted */</script>"
        return m.group(0)

    html = re.sub(r"<script([^>]*)>(.*?)</script>", script, html, flags=re.S | re.I)
    html = re.sub(r"[ \t]+", " ", html)
    html = re.sub(r"\n\s*\n+", "\n", html)
    if len(html) <= MAX_MARKUP_CHARS:
        return html, False
    return html[:MAX_MARKUP_CHARS] + "\n<!-- … markup truncated … -->", True


def _inline_local_css(html: str, root: Path, entry_dir: Path) -> str:
    """Put local stylesheets' text into the markup sent to the model, so it sees the
    styles and not just a filename."""
    def repl(m: re.Match) -> str:
        href = m.group(1)
        if re.match(r"^(https?:)?//", href):
            return m.group(0)
        path = (entry_dir / href.split("?")[0]).resolve()
        if root.resolve() not in path.parents or not path.is_file():
            return m.group(0)
        css = path.read_text(errors="replace")[:40_000]
        return f'<style data-from="{href}">\n{css}\n</style>'

    return re.sub(r"<link[^>]+rel=[\"']?stylesheet[\"']?[^>]*href=[\"']([^\"']+)[\"'][^>]*>", repl, html, flags=re.I)


# --------------------------------------------------------------------------- uploads


def _safe_extract(data: bytes, dest: Path) -> None:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as err:
        raise SourceError("That .zip file couldn't be opened.") from err
    infos = [i for i in zf.infolist() if not i.is_dir()]
    if len(infos) > MAX_ZIP_FILES:
        raise SourceError(f"The zip holds {len(infos)} files; the limit is {MAX_ZIP_FILES}.")
    if sum(i.file_size for i in infos) > MAX_ZIP_TOTAL:
        raise SourceError("The zip unpacks to more than 150 MB.")
    for info in infos:
        name = PurePosixPath(info.filename.replace("\\", "/"))
        if name.is_absolute() or ".." in name.parts or name.parts[0] == "__MACOSX":
            continue
        # Symlinks in a zip are an unpack-anywhere trick; skip them.
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            continue
        target = dest.joinpath(*name.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(zf.read(info))


def _entry_html(root: Path) -> Path:
    pages = sorted(root.rglob("*.htm*"), key=lambda p: (len(p.relative_to(root).parts), p.name.lower() != "index.html", p.name))
    pages = [p for p in pages if p.suffix.lower() in (".html", ".htm")]
    if not pages:
        raise SourceError("There's no .html file in that zip.")
    return pages[0]


def _public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    return bool(infos) and all(ipaddress.ip_address(i[4][0]).is_global for i in infos)


def from_upload(filename: str, data: bytes, kind: str = "html") -> DesignSource:
    if len(data) > MAX_UPLOAD_BYTES:
        raise SourceError("That file is over 60 MB.")
    name = filename or "mockup.html"
    src = DesignSource(kind=kind, title=Path(name).stem.replace("-", " ").replace("_", " ").strip() or "Website")

    with tempfile.TemporaryDirectory(prefix="wb-src-") as tmp:
        root = Path(tmp)
        if name.lower().endswith(".zip") or data[:4] == b"PK\x03\x04":
            _safe_extract(data, root)
            entry = _entry_html(root)
        elif name.lower().endswith((".html", ".htm")) or b"<html" in data[:5000].lower() or b"<body" in data[:20000].lower():
            entry = root / "index.html"
            entry.write_bytes(data)
        else:
            raise SourceError("Upload an .html file or a .zip of the mockup.")
        entry_dir = entry.parent

        # Every asset next to (or below) the page keeps its relative path, so the
        # generated code can reference it exactly as the mockup did.
        for f in entry_dir.rglob("*"):
            if f.is_file() and f != entry and f.suffix.lower() in ASSET_EXTENSIONS:
                rel = f.relative_to(entry_dir).as_posix()
                if f.suffix.lower() not in (".css", ".js", ".json"):  # code is re-written, not copied
                    src.assets[rel] = f.read_bytes()

        raw = entry.read_text(errors="replace")
        markup = raw
        try:
            shot = render.render(entry.as_uri())
            if shot.screenshot:
                src.screenshots.append(("Mockup as rendered", shot.screenshot))
            # Prefer the rendered DOM when scripts built the page: it has the real content.
            if shot.html.count("<") > raw.count("<") * 1.2:
                markup = shot.html
                src.notes.append("The mockup builds itself with JavaScript; the rendered page was used.")
            if shot.title and src.title in ("index", "Website", "mockup"):
                src.title = shot.title
        except render.RenderUnavailable as err:
            src.notes.append(f"The design couldn't be screenshotted, so it was built from the markup alone. {err}")
        except Exception as err:  # noqa: BLE001 — the raw Playwright text means nothing to the user
            log.warning("website builder: rendering the mockup failed: %s", err)
            src.notes.append("The design couldn't be screenshotted, so it was built from the markup alone.")

        markup = _inline_local_css(markup, root, entry_dir)
    markup = extract_data_images(markup, src.assets)
    src.markup, truncated = condense(markup)
    if truncated:
        src.notes.append("The mockup's markup is very large; the model saw the first ~90k characters plus the screenshot.")
    t = re.search(r"<title>(.*?)</title>", markup, re.I | re.S)
    if t and t.group(1).strip():
        src.title = " ".join(t.group(1).split())[:80]
    return src


def from_url(url: str, kind: str = "url") -> DesignSource:
    url = url.strip()
    p = urlparse(url)
    if p.scheme != "https" or not p.hostname:
        raise SourceError("Use the full https:// link.")
    if not _public_host(p.hostname):
        raise SourceError("That link points at a private address.")
    try:
        shot = render.render(url, wait_ms=4000)
    except render.RenderUnavailable as err:
        raise SourceError(f"Reading a link needs a browser to open it. {err}", 503) from err
    except Exception as err:  # noqa: BLE001
        raise SourceError(f"Couldn't open that link: {err}", 502) from err

    final = urlparse(shot.final_url)
    body_text = re.sub(r"<[^>]+>", " ", shot.html)
    looks_gated = (
        "/login" in final.path or "/signin" in final.path or "/auth" in final.path
        or (len(body_text.split()) < 80 and re.search(r"\b(log in|sign in|continue with google)\b", body_text, re.I))
    )
    if looks_gated:
        hint = (
            "Claude Design links only open for people signed in to your organization. In Claude Design use "
            "Share → Export → HTML (or .zip) and upload the file instead."
            if kind == "claude" else
            "That page asks for a sign-in. Make it public, or download the mockup and upload it."
        )
        raise SourceError(hint, 400)

    src = DesignSource(kind=kind, title=" ".join((shot.title or p.hostname).split())[:80], origin_url=url)
    if shot.screenshot:
        src.screenshots.append(("Design as rendered", shot.screenshot))
    markup = extract_data_images(shot.html, src.assets)
    src.markup, truncated = condense(markup)
    if truncated:
        src.notes.append("The page's markup is very large; the model saw the first ~90k characters plus the screenshot.")
    return src


def from_figma(url: str, token: str) -> DesignSource:
    try:
        d = figma.read_design(url, token)
    except figma.FigmaError as err:
        raise SourceError(str(err), err.status) from err
    return DesignSource(kind="figma", title=d.title, spec=d.spec, assets=d.assets,
                        screenshots=d.frames, notes=d.notes, origin_url=url)
