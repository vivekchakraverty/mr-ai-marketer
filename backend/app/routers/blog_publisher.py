"""Blog Publisher: connect websites, prove ownership, publish and schedule posts on them."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .. import config, db
from ..blogpublisher import publisher, render, store, wordpress
from ..blogpublisher.errors import PublishError

router = APIRouter(prefix="/blog-publisher", tags=["blog-publisher"])


class HtmlConnection(BaseModel):
    protocol: Literal["ftps", "ftp", "sftp", "github"] = "sftp"
    host: str = ""
    port: Optional[int] = Field(default=None, ge=1, le=65535)
    username: str = ""
    #: The folder the website is served from.
    root: str = ""
    #: Where posts go inside it.
    blogPath: str = "blog"
    repo: str = ""
    branch: str = "main"
    template: str = Field(default="", max_length=200_000)


class SiteRequest(BaseModel):
    kind: Literal["html", "wordpress"]
    name: str = Field(min_length=1, max_length=120)
    url: str
    html: Optional[HtmlConnection] = None
    #: Blank on an edit keeps the one already held.
    secret: str = ""


class CredentialsRequest(BaseModel):
    secrets: dict[str, str] = {}


class PostRequest(BaseModel):
    siteId: str
    title: str = Field(min_length=1, max_length=300)
    slug: str = ""
    markdown: str = Field(min_length=1, max_length=500_000)
    excerpt: str = Field(default="", max_length=500)
    coverUrl: str = ""
    coverAlt: str = Field(default="", max_length=500)
    categories: list[str] = Field(default=[], max_length=20)
    tags: list[str] = Field(default=[], max_length=30)
    libraryItemId: Optional[str] = None
    scheduledAt: Optional[str] = None


def _refuse(err: PublishError) -> HTTPException:
    return HTTPException(status_code=502 if err.transient else 400, detail=str(err))


def _clean_url(raw: str) -> str:
    text = raw.strip()
    if "://" not in text:
        text = f"https://{text}"
    try:
        parts = urlsplit(text)
        _ = parts.port
    except ValueError as err:
        raise HTTPException(status_code=400, detail="That website address is not valid.") from err
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.query or parts.fragment:
        raise HTTPException(status_code=400, detail="Enter the website address, for example https://example.com.")
    return f"{parts.scheme}://{parts.netloc.lower()}{parts.path.rstrip('/')}"


def _clean_folder(raw: str, what: str, *, absolute: bool) -> str:
    text = raw.strip().replace("\\", "/")
    parts = [p for p in text.split("/") if p and p != "."]
    if ".." in parts or any(ord(c) < 32 for c in text):
        raise HTTPException(status_code=400, detail=f"{what} cannot contain “..”.")
    return ("/" if absolute and text.startswith("/") else "") + "/".join(parts)


def _html_config(html: Optional[HtmlConnection]) -> dict:
    if html is None:
        raise HTTPException(status_code=400, detail="Say how to connect to this website.")
    blog_path = _clean_folder(html.blogPath, "The blog folder", absolute=False)
    if not re.fullmatch(r"[A-Za-z0-9._/-]*", blog_path):
        raise HTTPException(status_code=400, detail="Use only letters, numbers, dots and dashes in the blog folder.")
    template = html.template.strip()
    if template:
        try:
            render.check_template(template)
        except PublishError as err:
            raise _refuse(err) from err
    settings = {"protocol": html.protocol, "blogPath": blog_path, "template": template}
    if html.protocol == "github":
        repo = html.repo.strip().removeprefix("https://github.com/").removesuffix(".git").strip("/")
        if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", repo):
            raise HTTPException(status_code=400, detail="Enter the repository as owner/name.")
        return {
            **settings, "repo": repo, "branch": html.branch.strip() or "main",
            "root": _clean_folder(html.root, "The website folder", absolute=False),
        }
    host = html.host.strip()
    if not re.fullmatch(r"[A-Za-z0-9.:_-]+", host):
        raise HTTPException(status_code=400, detail="Enter the server name only, for example ftp.example.com.")
    if not html.username.strip():
        raise HTTPException(status_code=400, detail="Enter the username for the server.")
    return {
        **settings, "host": host, "port": html.port, "username": html.username.strip(),
        "root": _clean_folder(html.root, "The website folder", absolute=True),
    }


#: Changing any of these means the earlier proof was about somewhere else.
_PROOF_FIELDS = ("protocol", "host", "port", "username", "root", "repo", "branch")


def _site_out(site: dict) -> dict:
    return {
        "id": site["id"], "kind": site["kind"], "name": site["name"], "url": site["url"],
        "config": site["config"], "verifiedAt": site["verified_at"],
        "hasSecret": publisher.has_secret(site["id"]),
    }


def _site_or_404(site_id: str) -> dict:
    site = store.get_site(site_id)
    if not site:
        raise HTTPException(status_code=404, detail="That site is not connected.")
    return site


@router.post("/credentials")
def set_credentials(body: CredentialsRequest) -> dict:
    """Electron hands over the decrypted passwords at launch. They are kept in memory only."""
    publisher.set_secrets(body.secrets)
    return {"ok": True}


@router.get("/sites")
def list_sites() -> dict:
    return {"sites": [_site_out(s) for s in store.list_sites()]}


@router.post("/sites")
def add_site(body: SiteRequest) -> dict:
    if not body.secret.strip():
        raise HTTPException(status_code=400, detail="Enter the password, token or connection key.")
    settings = _html_config(body.html) if body.kind == "html" else {}
    site = store.add_site(body.kind, body.name.strip(), _clean_url(body.url), settings)
    publisher.set_secrets({site["id"]: body.secret})
    return {"site": _site_out(site)}


@router.put("/sites/{site_id}")
def edit_site(site_id: str, body: SiteRequest) -> dict:
    site = _site_or_404(site_id)
    if body.kind != site["kind"]:
        raise HTTPException(status_code=400, detail="Add this as a new site; its type cannot be changed.")
    url = _clean_url(body.url)
    old = site["config"]
    settings = _html_config(body.html) if body.kind == "html" else old
    same_place = url == site["url"] and not body.secret.strip() and all(
        settings.get(k) == old.get(k) for k in _PROOF_FIELDS
    )
    if same_place and body.kind == "html" and old.get("hostKey"):
        settings["hostKey"] = old["hostKey"]
    site = store.update_site(
        site_id, name=body.name.strip(), url=url, config=settings,
        verified_at=site["verified_at"] if same_place else None,
    )
    if body.secret.strip():
        publisher.set_secrets({site_id: body.secret})
    return {"site": _site_out(site)}


@router.delete("/sites/{site_id}")
def remove_site(site_id: str) -> dict:
    _site_or_404(site_id)
    if store.active_count(site_id):
        raise HTTPException(status_code=409, detail="Cancel this site's scheduled posts first, then remove it.")
    store.delete_site(site_id)
    publisher.forget_secret(site_id)
    return {"ok": True}


@router.post("/sites/{site_id}/verify")
def verify_site(site_id: str) -> dict:
    try:
        result = publisher.verify_site(_site_or_404(site_id))
    except PublishError as err:
        raise _refuse(err) from err
    return {"verified": result["verified"], "detail": result["detail"], "site": _site_out(result["site"])}


def _schedule(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    try:
        when = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as err:
        raise HTTPException(status_code=400, detail="That date and time is not valid.") from err
    if when.tzinfo is None:
        raise HTTPException(status_code=400, detail="That date and time has no time zone.")
    when = when.astimezone(timezone.utc)
    if when <= datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="That time has already passed. Pick a later one, or publish now.")
    return when.isoformat()


def _labels(values: list[str]) -> list[str]:
    return list(dict.fromkeys(v.strip()[:100] for v in values if v.strip()))


@router.get("/posts")
def list_posts() -> dict:
    return {"posts": store.list_posts()}


def _post_fields(site: dict, body: PostRequest, existing: Optional[dict] = None) -> dict:
    if not site["verified_at"]:
        raise HTTPException(status_code=400, detail=f"Verify that you own {site['url']} before publishing to it.")
    title, markdown = body.title.strip(), body.markdown.strip()
    if not title or not markdown:
        raise HTTPException(status_code=400, detail="A post needs a title and some text.")
    slug = render.slugify(body.slug or title)
    if existing and (existing["status"] == "published" or existing["page_id"] != existing["id"]):
        slug = existing["slug"]  # links to it are already out there
    if not slug and site["kind"] == "html":
        raise HTTPException(status_code=400, detail="Enter a page address using letters or numbers.")
    if site["kind"] == "html":
        if slug == "index":
            raise HTTPException(status_code=400, detail="“index” is the blog's front page. Pick another page address.")
        if store.slug_taken(site["id"], slug, existing["page_id"] if existing else ""):
            raise HTTPException(status_code=409, detail=f"Another post on this site already uses “{slug}”. Pick another page address.")
    if body.coverUrl and not body.coverUrl.startswith("/outputs/"):
        raise HTTPException(status_code=400, detail="The cover has to be an image made or saved in this app.")
    scheduled_at = _schedule(body.scheduledAt)
    try:
        # A missing picture is better found now than at three in the morning.
        if body.coverUrl:
            render.local_image(body.coverUrl)
        render.body_html(markdown, title, lambda path, _alt: path.name)
    except PublishError as err:
        raise _refuse(err) from err
    return {
        "library_item_id": body.libraryItemId, "title": title, "slug": slug,
        "markdown": markdown, "excerpt": body.excerpt.strip(), "cover_url": body.coverUrl,
        "cover_alt": body.coverAlt.strip(), "categories": _labels(body.categories), "tags": _labels(body.tags),
        "scheduled_at": scheduled_at,
    }


@router.post("/posts")
def create_post(body: PostRequest) -> dict:
    site = _site_or_404(body.siteId)
    return {"post": publisher.submit({"site_id": site["id"], **_post_fields(site, body)})}


def _post_or_404(post_id: str) -> dict:
    post = store.get_post(post_id)
    if not post:
        raise HTTPException(status_code=404, detail="That post was not found.")
    return post


@router.get("/posts/{post_id}")
def read_post(post_id: str) -> dict:
    return {"post": _post_or_404(post_id)}


@router.put("/posts/{post_id}")
def edit_post(post_id: str, body: PostRequest) -> dict:
    """Change a post and publish it again, now or on the schedule."""
    post = _post_or_404(post_id)
    site = _site_or_404(post["site_id"])
    if site["kind"] != "html":
        raise HTTPException(status_code=400, detail="This post is in WordPress. Edit it there.")
    try:
        return {"post": publisher.revise(post, _post_fields(site, body, post))}
    except PublishError as err:
        raise _refuse(err) from err


@router.post("/posts/{post_id}/cancel")
def cancel_post(post_id: str) -> dict:
    try:
        return {"post": publisher.cancel(_post_or_404(post_id))}
    except PublishError as err:
        raise _refuse(err) from err


@router.post("/posts/{post_id}/retry")
def retry_post(post_id: str) -> dict:
    try:
        return {"post": publisher.retry(_post_or_404(post_id))}
    except PublishError as err:
        raise _refuse(err) from err


@router.get("/library/{item_id}")
def from_library(item_id: str) -> dict:
    """A saved article, ready for the composer, with the pictures made alongside it."""
    item = db.get_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="That Library entry was not found.")
    images: list[str] = []
    if item.get("output_path"):
        path, root = Path(item["output_path"]).resolve(), config.OUTPUTS_DIR.resolve()
        if root in path.parents:
            # The Blog Writer saves its document and illustrations in one folder per article.
            # Other tools share a folder between entries, where the neighbours are unrelated.
            if item["tool"] == "Blog" and path.suffix.lower() == ".docx":
                found = sorted(p for p in path.parent.glob("image_*") if p.suffix.lower() in render.IMAGE_TYPES)
            else:
                found = [path] if path.suffix.lower() in render.IMAGE_TYPES and path.is_file() else []
            images = ["/outputs/" + p.relative_to(root).as_posix() for p in found]
    markdown = item.get("content") or ""
    heading = re.match(r"\s*#\s+(.+?)\s*#*\s*(?:\n|$)", markdown)
    return {"id": item["id"], "title": heading.group(1) if heading else item["title"], "markdown": markdown, "images": images}


@router.get("/wordpress-plugin")
def wordpress_plugin() -> Response:
    try:
        data = wordpress.plugin_zip()
    except PublishError as err:
        raise HTTPException(status_code=500, detail=str(err)) from err
    return Response(
        data, media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{wordpress.PLUGIN_SLUG}.zip"'},
    )
