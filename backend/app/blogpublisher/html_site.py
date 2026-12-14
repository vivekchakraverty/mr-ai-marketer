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
from urllib.parse import quote, urlsplit

import requests

from . import render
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


def publish(site: dict, secret: str, post: dict) -> dict:
    """Returns {url, notice}. Safe to repeat for the same post."""
    with open_transport(site["config"], secret) as remote:
        return _publish(site, remote, post)


def _publish(site: dict, remote: Transport, post: dict) -> dict:
    config = site["config"]
    blog, slug = config.get("blogPath") or "", post["slug"]
    page_path, manifest_path = _join(blog, f"{slug}.html"), _join(blog, MANIFEST)
    marker = render.post_marker(post["id"])

    # Everything that can refuse does so before the first write.
    existing = remote.read(page_path)
    if existing is not None and marker.encode() not in existing:
        raise PublishError(
            f"{public_url(site, page_path)} already exists and is not this post, so it was left alone. "
            "Change the post's address and publish again."
        )
    entries = render.parse_manifest(remote.read(manifest_path), manifest_path)

    placed: dict[Path, str] = {}
    used: set[str] = set()

    def place(path: Path, _alt: str = "") -> str:
        if path not in placed:
            placed[path] = f"images/{slug}/{_image_name(path, used)}"
        return placed[path]

    content = render.body_html(post["markdown"], post["title"], place)
    cover = cover_url = ""
    if post["cover_url"]:
        relative = place(render.local_image(post["cover_url"]))
        cover_url = public_url(site, _join(blog, relative))
        cover = f'<img src="{relative}" alt="{render.escape(post["cover_alt"], quote=True)}">'

    previous = next((e for e in entries if e["id"] == post["id"]), None)
    stamp = datetime.now(timezone.utc)
    date_iso = previous["date"] if previous else stamp.isoformat(timespec="seconds")
    local = datetime.fromisoformat(date_iso).astimezone()
    date_text = previous["date_text"] if previous else f"{local.day} {local:%B %Y}"
    excerpt = post["excerpt"] or render.plain_excerpt(post["markdown"], post["title"])
    url = public_url(site, page_path)

    page = render.page_html(
        config.get("template") or render.DEFAULT_TEMPLATE,
        {
            "title": post["title"],
            "content": content,
            "description": excerpt,
            "date": date_text,
            "date_iso": date_iso,
            "url": url,
            "blog_url": public_url(site, blog + "/") if blog else site["url"] + "/",
            "site_name": site["name"],
            "cover": cover,
            "cover_url": cover_url,
            "tags": ", ".join(post["tags"]),
        },
        post["id"],
    )

    for path, relative in placed.items():
        remote.write(_join(blog, relative), path.read_bytes())
    remote.write(page_path, page.encode())

    entry = {
        "id": post["id"], "slug": slug, "title": post["title"], "excerpt": excerpt,
        "date": date_iso, "date_text": date_text,
    }
    entries = sorted(
        [entry, *(e for e in entries if e["id"] != post["id"])], key=lambda e: e["date"], reverse=True
    )
    remote.write(manifest_path, (json.dumps(entries, indent=1, ensure_ascii=False) + "\n").encode())

    notices = []
    index_path = _join(blog, "index.html")
    index = remote.read(index_path)
    if index is None:
        remote.write(index_path, render.index_page(site["name"], entries).encode())
    else:
        try:
            updated = render.update_index(index.decode("utf-8"), entries)
        except UnicodeDecodeError:
            updated = None  # not UTF-8; rewriting it would garble the rest of the page
        if updated is None:
            notices.append(
                f"{public_url(site, index_path)} is your own page, so the post was not added to it. To have posts "
                f"listed there, put {render.LIST_START} and {render.LIST_END} where the list should go."
            )
        else:
            remote.write(index_path, updated.encode())
    remote.commit(f"Publish “{post['title']}”")

    # The files are in place whatever this says, so a failed look is a note and not a failure.
    try:
        live = marker in (_fetch(url) or "")
    except PublishError:
        live = False
    if not live:
        notices.append(
            "Your site deploys from GitHub, so the page should appear in a minute or two."
            if remote.deploys_later
            else "The page was uploaded but did not show up when checked. A cache may need a few minutes."
        )
    return {"url": url, "notice": " ".join(notices)}
