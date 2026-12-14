"""The website editor's API. The sites and the schedule belong to the Blog Publisher."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from ..blogpublisher import cms, render
from ..blogpublisher.errors import PublishError
from .blog_publisher import _refuse, _site_or_404

router = APIRouter(prefix="/site-cms", tags=["site-cms"])


class ImageEdit(BaseModel):
    src: Optional[str] = None
    alt: Optional[str] = None


class PageEdit(BaseModel):
    """Changes to a page that is still only in the editor. Leave a field out to keep it."""

    html: str = Field(max_length=cms.MAX_PAGE)
    title: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = Field(default=None, max_length=1000)
    image: Optional[str] = Field(default=None, max_length=2000)
    texts: dict[int, str] = {}
    images: dict[int, ImageEdit] = {}


class PageSave(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    html: str = Field(max_length=cms.MAX_PAGE)
    #: Missing for a new page.
    version: Optional[str] = None


class PreviewRequest(BaseModel):
    title: str = ""
    slug: str = ""
    markdown: str = Field(default="", max_length=500_000)
    excerpt: str = ""
    coverUrl: str = ""
    coverAlt: str = ""
    tags: list[str] = []


def _do(action, *args):
    try:
        return action(*args)
    except PublishError as err:
        raise _refuse(err) from err


@router.post("/edit")
def edit_html(body: PageEdit) -> dict:
    images = {i: e.model_dump(exclude_none=True) for i, e in body.images.items()}
    try:
        return cms.edit(
            body.html, title=body.title, description=body.description, image=body.image,
            texts=body.texts, images=images,
        )
    except PublishError as err:
        raise _refuse(err) from err


async def _bytes(file: UploadFile) -> bytes:
    # One byte over the limit is enough for the check that names it to refuse.
    return await file.read(cms.MAX_IMAGE + 1)


@router.post("/images")
async def add_local_image(file: UploadFile = File(...)) -> dict:
    """A picture for a post. It stays here until the post is published."""
    return {"url": _do(cms.keep_image, file.filename or "", await _bytes(file))}


@router.get("/sites/{site_id}/files")
def list_files(site_id: str, folder: str = "") -> dict:
    return _do(cms.browse, _site_or_404(site_id), folder)


@router.get("/sites/{site_id}/posts")
def list_site_posts(site_id: str) -> dict:
    return {"posts": _do(cms.posts, _site_or_404(site_id))}


@router.delete("/sites/{site_id}/posts/{page_id}")
def delete_site_post(site_id: str, page_id: str) -> dict:
    return {"notice": _do(cms.delete_post, _site_or_404(site_id), page_id)}


@router.post("/sites/{site_id}/preview")
def preview(site_id: str, body: PreviewRequest) -> dict:
    site = _site_or_404(site_id)
    if site["kind"] != "html":
        raise HTTPException(status_code=400, detail="WordPress decides how its own posts look.")
    if body.coverUrl and not body.coverUrl.startswith("/outputs/"):
        raise HTTPException(status_code=400, detail="The cover has to be an image made or saved in this app.")
    post = {
        "title": body.title or "Untitled", "slug": render.slugify(body.slug or body.title) or "untitled",
        "markdown": body.markdown, "excerpt": body.excerpt, "cover_url": body.coverUrl,
        "cover_alt": body.coverAlt, "tags": body.tags,
    }
    return {"html": _do(cms.preview_post, site, post)}


@router.get("/sites/{site_id}/page")
def open_page(site_id: str, path: str) -> dict:
    return _do(cms.read_page, _site_or_404(site_id), path)


@router.get("/sites/{site_id}/starter")
def starter_page(site_id: str) -> dict:
    return {"html": cms.starter(_site_or_404(site_id))}


@router.put("/sites/{site_id}/page")
def save_page(site_id: str, body: PageSave) -> dict:
    return _do(cms.save_page, _site_or_404(site_id), body.path, body.html, body.version)


@router.delete("/sites/{site_id}/page")
def delete_page(site_id: str, path: str, version: str) -> dict:
    _do(cms.delete_page, _site_or_404(site_id), path, version)
    return {"ok": True}


@router.post("/sites/{site_id}/images")
async def add_site_image(site_id: str, file: UploadFile = File(...), folder: str = Form("images")) -> dict:
    from fastapi.concurrency import run_in_threadpool

    data = await _bytes(file)
    # Talking to the site takes seconds, and this handler runs on the loop every request shares.
    return await run_in_threadpool(_do, cms.upload_image, _site_or_404(site_id), folder, file.filename or "", data)


@router.delete("/sites/{site_id}/images")
def delete_site_image(site_id: str, path: str) -> dict:
    _do(cms.delete_image, _site_or_404(site_id), path)
    return {"ok": True}


@router.get("/sites/{site_id}/history")
def list_history(site_id: str) -> dict:
    return {"changes": _do(cms.history, _site_or_404(site_id))}


@router.post("/sites/{site_id}/history/{batch_id}/restore")
def restore_change(site_id: str, batch_id: str) -> dict:
    return {"notice": _do(cms.restore, _site_or_404(site_id), batch_id)}
