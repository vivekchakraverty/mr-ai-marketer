"""Publishing to a website made of plain HTML files.

What lands on the site, inside its blog folder:

    <slug>.html          the post
    images/<slug>/…      its pictures
    mraim-posts.json     the list of posts this app put there
    index.html           the blog's front page, only if there was none or it has our markers

The list lives on the site, not in this app's database, so removing and re-adding the site,
or publishing to it from a second computer, does not lose earlier posts from the front page.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import quote, urlsplit

import requests

from . import render, store
from .backups import Recorded
from .errors import PublishError
from .transports import Transport, open_transport

MANIFEST = "mraim-posts.json"
_FETCH_LIMIT = 2 * 1024 * 1024


def _join(*parts: str) -> str:
    return "/".join(p.strip("/") for p in parts if p.strip("/"))


def public_url(site: dict, path: str) -> str:
    return f"{site['url']}/{quote(path)}"


def _bare_host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def _fetch(url: str) -> str | None:
    """A public page's text, bypassing caches. None when it is not there (yet)."""
    try:
        with requests.get(
            url,
            params={"mraim": str(time.time_ns())},
            headers={"User-Agent": "MrAIMarketer/1.0", "Cache-Control": "no-cache"},
            timeout=20,
            stream=True,
        ) as response:
            # A parked or sold domain that forwards elsewhere is not this site answering.
            if not response.ok or _bare_host(response.url) != _bare_host(url):
                return None
            body = b""
            for chunk in response.iter_content(65536):
                body += chunk
                if len(body) > _FETCH_LIMIT:
                    break
            return body.decode("utf-8", "replace")
    except requests.RequestException as err:
        raise PublishError(f"Could not open {url}: {err}", transient=True) from err


def verify(site: dict, secret: str) -> dict:
    """Prove the connection and the address are the same website.

    A file with a secret in it goes up through the connection and is then read back from the
    public address. That shows more than a tag pasted into a page would: not only that the
    user controls the domain, but that what this app uploads is what that domain serves.
    """
    token = site["verify_token"]
    name = f"mraim-verify-{token[:12]}.txt"
    content = f"mr-ai-marketer-site-verification: {token}"
    with open_transport(site["config"], secret) as remote:
        if (remote.read(name) or b"").decode("utf-8", "replace").strip() != content:
            remote.write(name, (content + "\n").encode())
            remote.commit("Verify this site for Mr. AI Marketer")
        host_key = getattr(remote, "host_key", None)
        deploys_later = remote.deploys_later

    url = public_url(site, name)
    for attempt in range(3):
        if attempt:
            time.sleep(2)
        if (_fetch(url) or "").strip() == content:
            return {"verified": True, "hostKey": host_key}
    if deploys_later:
        detail = (
            f"The check file is in your repository but {url} is not live yet. "
            "Sites usually take a minute or two to deploy; press Verify again then."
        )
    else:
        detail = (
            f"The check file was uploaded, but {url} does not show it. The folder is probably not the one "
            "your website is served from. Common ones are public_html, www and htdocs."
        )
    return {"verified": False, "hostKey": host_key, "detail": detail}


def _image_name(path: Path, used: set[str]) -> str:
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", path.stem).strip("-") or "image"
    name, n = f"{stem}{path.suffix.lower()}", 1
    while name in used:
        n += 1
        name = f"{stem}-{n}{path.suffix.lower()}"
    used.add(name)
    return name


def open_site(site: dict, secret: str, kind: str, label: str) -> Recorded:
    """Every change to a site goes through here, so every file it replaces is kept first."""
    return Recorded(open_transport(site["config"], secret), site, kind, label)


def blog_path(site: dict, name: str = "") -> str:
    return _join(site["config"].get("blogPath") or "", name)


def compose(site: dict, post: dict, place: Callable[..., str], date_iso: str, date_text: str) -> str:
    """The whole page. `place` is given each local picture and answers with its address."""
    content = render.body_html(post["markdown"], post["title"], place)
    cover = cover_url = ""
    if post["cover_url"]:
        relative = place(render.local_image(post["cover_url"]))
        cover_url = relative if relative.startswith("data:") else public_url(site, blog_path(site, relative))
        cover = f'<img src="{relative}" alt="{render.escape(post["cover_alt"], quote=True)}">'
    blog = blog_path(site)
    return render.page_html(
        site["config"].get("template") or render.DEFAULT_TEMPLATE,
        {
            "title": post["title"],
            "content": content,
            "description": post["excerpt"] or render.plain_excerpt(post["markdown"], post["title"]),
            "date": date_text,
            "date_iso": date_iso,
            "url": public_url(site, blog_path(site, f"{post['slug']}.html")),
            "blog_url": public_url(site, blog + "/") if blog else site["url"] + "/",
            "site_name": site["name"],
            "cover": cover,
            "cover_url": cover_url,
            "tags": ", ".join(post["tags"]),
        },
        post["page_id"],
    )


def today() -> tuple[str, str]:
    stamp = datetime.now(timezone.utc)
    local = stamp.astimezone()
    return stamp.isoformat(timespec="seconds"), f"{local.day} {local:%B %Y}"


def read_listing(site: dict, remote: Transport) -> list[dict]:
    path = blog_path(site, MANIFEST)
    return render.parse_manifest(remote.read(path), path)


def write_listing(site: dict, remote: Transport, entries: list[dict]) -> str:
    """Store the list of posts and show it on the blog's front page. Returns a note, if any."""
    entries = sorted(entries, key=lambda e: e["date"], reverse=True)
    remote.write(blog_path(site, MANIFEST), (json.dumps(entries, indent=1, ensure_ascii=False) + "\n").encode())
    index_path = blog_path(site, "index.html")
    index = remote.read(index_path)
    if index is None:
        remote.write(index_path, render.index_page(site["name"], entries).encode())
        return ""
    try:
        updated = render.update_index(index.decode("utf-8"), entries)
    except UnicodeDecodeError:
        updated = None  # not UTF-8; rewriting it would garble the rest of the page
    if updated is None:
        return (
            f"{public_url(site, index_path)} is your own page, so its list of posts was not changed. To have posts "
            f"listed there, put {render.LIST_START} and {render.LIST_END} where the list should go."
        )
    remote.write(index_path, updated.encode())
    return ""


def publish(site: dict, secret: str, post: dict) -> dict:
    """Returns {url, notice}. Safe to repeat for the same post."""
    with open_site(site, secret, "post", f"Published “{post['title']}”") as remote:
        return _publish(site, remote, post)


def _publish(site: dict, remote: Recorded, post: dict) -> dict:
    slug, page_id = post["slug"], post["page_id"]
    page_path = blog_path(site, f"{slug}.html")
    marker = render.post_marker(page_id)

    # Everything that can refuse does so before the first write.
    existing = remote.read(page_path)
    if existing is not None and marker.encode() not in existing:
        raise PublishError(
            f"{public_url(site, page_path)} already exists and is not this post, so it was left alone. "
            "Change the post's address and publish again."
        )
    entries = read_listing(site, remote)

    placed: dict[Path, str] = {}
    used: set[str] = set()

    def place(path: Path, _alt: str = "") -> str:
        if path not in placed:
            placed[path] = f"images/{slug}/{_image_name(path, used)}"
        return placed[path]

    previous = next((e for e in entries if e["id"] == page_id), None)
    date_iso, date_text = (previous["date"], previous["date_text"]) if previous else today()
    url = public_url(site, page_path)
    page = compose(site, post, place, date_iso, date_text)
    live = store.live_posts(site["id"]).get(page_id)
    remote.meta = {"page_id": page_id, "entry": previous, "post_id": live["id"] if live else None}

    for path, relative in placed.items():
        remote.write(blog_path(site, relative), path.read_bytes())
    remote.write(page_path, page.encode())

    entry = {
        "id": page_id, "slug": slug, "title": post["title"],
        "excerpt": post["excerpt"] or render.plain_excerpt(post["markdown"], post["title"]),
        "date": date_iso, "date_text": date_text,
    }
    notices = [write_listing(site, remote, [entry, *(e for e in entries if e["id"] != page_id)])]
    remote.commit(f"Publish “{post['title']}”")

    # The files are in place whatever this says, so a failed look is a note and not a failure.
    try:
        visible = marker in (_fetch(url) or "")
    except PublishError:
        visible = False
    if not visible:
        notices.append(
            "Your site deploys from GitHub, so the page should appear in a minute or two."
            if remote.deploys_later
            else "The page was uploaded but did not show up when checked. A cache may need a few minutes."
        )
    return {"url": url, "notice": " ".join(filter(None, notices))}
