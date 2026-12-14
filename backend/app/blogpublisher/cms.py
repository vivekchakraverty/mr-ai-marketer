"""The website editor: looking after what is already on an HTML site.

Blog posts are written and scheduled by publisher.py as before; this adds taking them down,
the site's other pages, its pictures, and putting back what an earlier change replaced.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import posixpath
import re
import uuid
import warnings
from pathlib import Path
from typing import Iterator

from .. import config
from . import backups, html_site, page_edit, publisher, render, store
from .backups import Recorded
from .errors import PublishError

PAGE_TYPES = (".html", ".htm")
MAX_PAGE = 3 * 1024 * 1024
MAX_IMAGE = 15 * 1024 * 1024
_HOME = ("index.html", "index.htm")
_MARKER = re.compile(r"<!-- mr-ai-marketer:post:([0-9a-f-]+) -->")


@contextlib.contextmanager
def session(site: dict, label: str = "", kind: str = "page") -> Iterator[Recorded]:
    """One visit to the site, under the same lock the scheduler publishes with."""
    if site["kind"] != "html":
        raise PublishError("This is a WordPress site. Edit its pages and posts in WordPress.")
    if not site["verified_at"]:
        raise PublishError(f"Verify that you own {site['url']} before editing it.")
    secret = publisher.secret_for(site)
    with publisher.site_lock(site["id"]), html_site.open_site(site, secret, kind, label) as remote:
        yield remote


def clean_path(raw: str, *, kinds: tuple[str, ...] | None = None, new: bool = False) -> str:
    """A path inside the web root, or a refusal. With `new`, only characters that survive in a URL."""
    path = raw.strip().replace("\\", "/").strip("/")
    parts = path.split("/") if path else []
    if any(p.startswith(".") or not p.strip() for p in parts) or any(ord(c) < 32 for c in path):
        raise PublishError("That is not a place this app can edit.")
    if kinds is not None and not path.lower().endswith(kinds):
        raise PublishError(f"Only {' and '.join(kinds)} files can be used here.")
    if new and not re.fullmatch(r"[A-Za-z0-9._/-]+", path):
        raise PublishError("Use only letters, numbers, dots and dashes in the page address.")
    return path


# --- Looking ----------------------------------------------------------------


def browse(site: dict, folder: str) -> dict:
    folder = clean_path(folder)
    with session(site) as remote:
        found = remote.list(folder)
    if found is None:
        raise PublishError(f"There is no folder “{folder or '/'}” on this site.")
    result: dict = {"folder": folder, "folders": [], "pages": [], "images": []}
    for entry in sorted(found, key=lambda e: e.name.lower()):
        if entry.name.startswith("."):
            continue
        path = html_site._join(folder, entry.name)
        ext = posixpath.splitext(entry.name)[1].lower()
        if entry.is_folder:
            result["folders"].append({"name": entry.name, "path": path})
        elif ext in PAGE_TYPES or ext in render.IMAGE_TYPES:
            result["pages" if ext in PAGE_TYPES else "images"].append(
                {
                    "name": entry.name, "path": path, "size": entry.size, "modified": entry.modified,
                    "url": html_site.public_url(site, path),
                }
            )
    return result


def posts(site: dict) -> list[dict]:
    """Posts on the site, from the list the site itself keeps. `post_id` is missing for one
    that was published from another computer: its page is there, but not the text behind it."""
    with session(site) as remote:
        entries = html_site.read_listing(site, remote)
    live = store.live_posts(site["id"])
    return [
        {
            "page_id": e["id"], "slug": e["slug"], "title": e["title"], "excerpt": e.get("excerpt", ""),
            "date": e["date"], "path": html_site.blog_path(site, f"{e['slug']}.html"),
            "url": html_site.public_url(site, html_site.blog_path(site, f"{e['slug']}.html")),
            "post_id": live[e["id"]]["id"] if e["id"] in live else None,
        }
        for e in entries
    ]


# --- Pages ------------------------------------------------------------------


def _version(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _text(data: bytes, path: str) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as err:
        raise PublishError(f"{path} is not saved as UTF-8, so editing it here would garble it.") from err


def read_page(site: dict, path: str) -> dict:
    path = clean_path(path, kinds=PAGE_TYPES)
    with session(site) as remote:
        data = remote.read(path)
    if data is None:
        raise PublishError(f"{path} is no longer on the site.")
    if len(data) > MAX_PAGE:
        raise PublishError(f"{path} is too large to edit here.")
    html = _text(data, path)
    marker = _MARKER.search(html)
    return {
        "path": path, "url": html_site.public_url(site, path), "version": _version(data),
        # Text boxes turn every line ending into \n; save_page puts the page's own back.
        "html": html.replace("\r\n", "\n"), "page_id": marker.group(1) if marker else None,
    }


def save_page(site: dict, path: str, html: str, version: str | None) -> dict:
    """`version` is what the page was when it was opened, or None for a page that is new."""
    path = clean_path(path, kinds=PAGE_TYPES, new=version is None)
    if not html.strip():
        raise PublishError("The page is empty. Delete it instead if you no longer want it.")
    with session(site, f"{'Created' if version is None else 'Edited'} {path}") as remote:
        current = remote.read(path)
        if version is None and current is not None:
            raise PublishError(f"{path} already exists. Pick another address.")
        if version is not None and current is None:
            raise PublishError(f"{path} is no longer on the site. Save it as a new page instead.")
        if current is not None:
            if _version(current) != version:
                raise PublishError(f"{path} was changed on the site after you opened it. Open it again to edit that version.")
            before = _text(current, path)
            # Without its mark the app would not recognise its own post the next time.
            marker = _MARKER.search(before)
            if marker and marker.group(0) not in html:
                html = html.rstrip() + "\n" + marker.group(0) + "\n"
            html = html.replace("\r\n", "\n")
            if "\r\n" in before:
                html = html.replace("\n", "\r\n")
        data = html.encode("utf-8")
        remote.write(path, data)
        remote.commit(f"{'Create' if version is None else 'Edit'} {path}")
        later = remote.deploys_later
    return {
        "path": path, "url": html_site.public_url(site, path), "version": _version(data),
        "notice": "Your site deploys from GitHub, so the change should appear in a minute or two." if later else "",
    }


def delete_page(site: dict, path: str, version: str) -> None:
    path = clean_path(path, kinds=PAGE_TYPES)
    if path in _HOME:
        raise PublishError("This is the site's home page. Edit it instead of deleting it.")
    with session(site, f"Deleted {path}") as remote:
        current = remote.read(path)
        if current is None:
            return
        if _version(current) != version:
            raise PublishError(f"{path} was changed on the site after you opened it. Open it again first.")
        marker = _MARKER.search(current.decode("utf-8", "replace"))
        if marker:
            entry = next((e for e in html_site.read_listing(site, remote) if e["id"] == marker.group(1)), None)
            if entry and html_site.blog_path(site, f"{entry['slug']}.html") == path:
                raise PublishError("This page is a blog post. Delete it under Posts, so that it leaves the blog's list too.")
        remote.delete(path)
        remote.commit(f"Delete {path}")


# --- Posts ------------------------------------------------------------------


def delete_post(site: dict, page_id: str) -> str:
    """Take a post down: its page, its pictures and its place in the list. Returns a note, if any."""
    if store.waiting_change(site["id"], page_id):
        raise PublishError("A change to this post is scheduled. Cancel that first, then delete the post.")
    with session(site, kind="post") as remote:
        entries = html_site.read_listing(site, remote)
        entry = next((e for e in entries if e["id"] == page_id), None)
        if entry is None:
            raise PublishError("This post is no longer in the site's list of posts.")
        slug = entry["slug"]
        # The list is a file on the site and could say anything. This becomes a folder to empty.
        if not slug or render.slugify(slug) != slug:
            raise PublishError("The site's list of posts has an address in it that this app did not write.")
        live = store.live_posts(site["id"]).get(page_id)
        remote.label = f"Deleted the post “{entry['title']}”"
        remote.meta = {"page_id": page_id, "entry": entry, "post_id": live["id"] if live else None}
        notice = ""
        page_path, images = html_site.blog_path(site, f"{slug}.html"), html_site.blog_path(site, f"images/{slug}")
        page = remote.read(page_path)
        # The page goes before the list, so that if the connection drops the post is still
        # listed here and can be deleted again.
        if page is not None and render.post_marker(page_id).encode() not in page:
            notice = f"{page_path} has since become a different page, so it was left on the site."
        else:
            remote.delete(page_path)
            for picture in remote.list(images) or []:
                if not picture.is_folder:
                    remote.delete(f"{images}/{picture.name}")
        listing = html_site.write_listing(site, remote, [e for e in entries if e["id"] != page_id])
        remote.commit(f"Delete “{entry['title']}”")
    store.retire(site["id"], page_id, "deleted")
    return " ".join(filter(None, [notice, listing]))


def preview_post(site: dict, post: dict) -> str:
    """The page as it will look, with this computer's pictures inside it."""

    def place(path: Path, _alt: str = "") -> str:
        kind = {".jpg": "jpeg"}.get(path.suffix.lower(), path.suffix.lower()).lstrip(".")
        return f"data:image/{kind};base64,{base64.b64encode(path.read_bytes()).decode()}"

    return html_site.compose(site, {**post, "page_id": "preview"}, place, *html_site.today())


# --- Pictures ---------------------------------------------------------------


def _check_image(name: str, data: bytes) -> str:
    """Returns a safe file name. The type comes from the bytes, not from what the file is called."""
    from PIL import Image

    if len(data) > MAX_IMAGE:
        raise PublishError("That picture is larger than 15 MB. Make it smaller first; visitors have to download it.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                kind = (image.format or "").lower()
                image.verify()
    except Exception as err:  # noqa: BLE001 — Pillow raises many kinds for a file that is not a picture
        raise PublishError("That file is not a picture this app can read. Use PNG, JPEG, WebP or GIF.") from err
    ext = {"png": ".png", "jpeg": ".jpg", "webp": ".webp", "gif": ".gif"}.get(kind)
    if ext is None:
        raise PublishError("Use a PNG, JPEG, WebP or GIF picture.")
    return (render.slugify(posixpath.splitext(posixpath.basename(name.replace("\\", "/")))[0]) or "picture") + ext


def keep_image(name: str, data: bytes) -> str:
    """Save a picture for a post on this computer; it goes to the site with the post."""
    name = _check_image(name, data)
    folder = config.OUTPUTS_DIR / "site-images" / uuid.uuid4().hex
    folder.mkdir(parents=True)
    (folder / name).write_bytes(data)
    return f"/outputs/site-images/{folder.name}/{name}"


def upload_image(site: dict, folder: str, name: str, data: bytes) -> dict:
    """Put a picture on the site itself, beside the ones already there."""
    folder, name = clean_path(folder), _check_image(name, data)
    with session(site, f"Added {name}") as remote:
        taken = {e.name.lower() for e in remote.list(folder) or []}
        stem, ext = posixpath.splitext(name)
        n = 1
        while name in taken:
            n += 1
            name = f"{stem}-{n}{ext}"
        path = html_site._join(folder, name)
        remote.write(path, data)
        remote.commit(f"Add {path}")
    return {"path": path, "url": html_site.public_url(site, path)}


def delete_image(site: dict, path: str) -> None:
    path = clean_path(path, kinds=tuple(sorted(render.IMAGE_TYPES)))
    with session(site, f"Deleted {path}") as remote:
        remote.delete(path)
        remote.commit(f"Delete {path}")


# --- Putting things back ----------------------------------------------------


def _restorable(site: dict, batch: dict) -> list[dict]:
    """The list of posts is rebuilt, never put back: an old copy would drop newer posts."""
    derived = {html_site.blog_path(site, html_site.MANIFEST)}
    if batch["kind"] == "post":
        derived.add(html_site.blog_path(site, "index.html"))
    return [f for f in batch["files"] if f["path"] not in derived]


def history(site: dict, limit: int = 50) -> list[dict]:
    """Changes that can be undone, newest first."""
    found = []
    for batch in backups.list_batches(site["url"]):
        files = _restorable(site, batch)
        if files:
            found.append(
                {"id": batch["id"], "label": batch["label"], "created_at": batch["created_at"],
                 "files": [f["path"] for f in files]}
            )
    return found[:limit]


def restore(site: dict, batch_id: str) -> str:
    """Put back what one change replaced. The current files are kept first, so this can be undone too."""
    batch = backups.get_batch(site["url"], batch_id)
    files = _restorable(site, batch) if batch else []
    if not files:
        raise PublishError("There is nothing to put back for that change.")
    contents = {f["path"]: backups.content(f["id"]) for f in files}
    meta = batch["meta"]
    page_id, entry = meta.get("page_id"), meta.get("entry")
    if page_id and store.waiting_change(site["id"], page_id):
        raise PublishError("A change to this post is scheduled. Cancel that first.")
    notice = ""
    with session(site, f"Undid: {batch['label']}", batch["kind"]) as remote:
        entries = html_site.read_listing(site, remote)
        current_row = None
        if page_id and entry:
            page_path = html_site.blog_path(site, f"{entry['slug']}.html")
            page = remote.read(page_path)
            if page is not None and render.post_marker(page_id).encode() not in page:
                raise PublishError(f"{page_path} is a different page now. Move that one first.")
            current_row = store.live_posts(site["id"]).get(page_id)
            remote.meta = {
                "page_id": page_id, "entry": next((e for e in entries if e["id"] == page_id), None),
                "post_id": current_row["id"] if current_row else None,
            }
            entries = [entry, *(e for e in entries if e["id"] != page_id)]
        for path, data in contents.items():
            remote.write(path, data)
        if (page_id and entry) or (entries and html_site.blog_path(site, "index.html") in contents):
            notice = html_site.write_listing(site, remote, entries)
        remote.commit(f"Undo: {batch['label']}")
    if page_id and entry:
        store.retire(site["id"], page_id, "replaced")
        earlier = store.get_post(meta["post_id"]) if meta.get("post_id") else None
        if earlier:
            store.update_post(earlier["id"], status="published")
    return notice


def starter(site: dict) -> str:
    """A new page in the built-in design, for a site with nothing better to copy."""
    return render.starter_page(site["name"])


def edit(html: str, **changes) -> dict:
    """Apply edits to a page's source and describe the result. Touches no site."""
    html = page_edit.apply(html, **changes)
    return {"html": html, **page_edit.outline(html)}
