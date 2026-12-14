from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from ..services import blog_links, brand_voice, docx_links, tranco
from ..services.genqueue import queue_slot
from gradio_client import Client
from pydantic import BaseModel

from .. import config, db

router = APIRouter(prefix="/blog-writer", tags=["blog-writer"])

_client: Client | None = None
_client_space: str = ""


def _get_client() -> Client:
    """The Space is user-configured (config.BLOG_WRITER_SPACE) — there is no default.

    Cached per Space id so changing the setting takes effect without a restart.
    """
    global _client, _client_space
    space_id = config.require_space(config.BLOG_WRITER_SPACE, "BLOG_WRITER_SPACE", "Blog Writer")
    if _client is None or _client_space != space_id:
        _client = Client(space_id)
        _client_space = space_id
    return _client


class GenerateBlogRequest(BaseModel):
    topic: str
    primaryKeyword: str = ""
    secondaryKeyword: str = ""
    brief: str = ""
    targetWordCount: int = 1200
    contentGoal: str = "Informational"
    # Optional Library id of a Brand Studio document; folded into `brief` below.
    brandVoiceId: str = ""
    # The user's own site, for internal links (sitemap / WordPress API / RSS). Optional.
    siteUrl: str = ""
    addLinks: bool = True
    hfToken: str = ""


class BlogImage(BaseModel):
    url: str
    caption: str | None = None


class BlogLink(BaseModel):
    kind: str  # outbound | internal
    url: str
    anchor: str
    title: str
    domain: str
    score: float
    trancoRank: int | None = None


class GenerateBlogResponse(BaseModel):
    title: str
    markdown: str
    images: list[BlogImage]
    docxPath: str | None
    docxUrl: str | None
    libraryId: str
    links: list[BlogLink] = []
    linkNotes: list[str] = []
    wordCount: int = 0


def _outputs_url(path: Path) -> str:
    return "/outputs/" + path.resolve().relative_to(config.OUTPUTS_DIR.resolve()).as_posix()


@router.post("/generate", response_model=GenerateBlogResponse, dependencies=[Depends(queue_slot("space"))])
def generate_blog(body: GenerateBlogRequest) -> GenerateBlogResponse:
    if not body.topic.strip():
        raise HTTPException(status_code=400, detail="Topic is required.")
    if not body.hfToken.strip():
        raise HTTPException(status_code=400, detail="Please connect your Hugging Face account.")

    if body.addLinks:
        # The Space takes minutes; build or refresh the Tranco index meanwhile so the
        # link step doesn't wait on an 8 MB download afterwards.
        tranco.warm_in_background()

    try:
        client = _get_client()
        progress, preview, gallery, docx_file = client.predict(
            topic=body.topic,
            primary=body.primaryKeyword,
            secondary=body.secondaryKeyword,
            brief=brand_voice.apply_voice(body.brief, body.brandVoiceId),
            target_wordcount=body.targetWordCount,
            content_goal=body.contentGoal,
            hf_token=body.hfToken,
            api_name="/generate",
        )
    except Exception as err:  # noqa: BLE001 — surface Space/network failures as a clean API error
        raise HTTPException(status_code=502, detail=f"Blog generation failed: {err}") from err

    if isinstance(progress, str) and progress.lower().startswith(("error", "please")):
        raise HTTPException(status_code=502, detail=progress)

    # gradio_client downloads file/image outputs into its own temp dir, which isn't
    # guaranteed to outlive this process — copy anything we want to keep into our own
    # per-run output directory before returning.
    run_dir = config.OUTPUTS_DIR / "blog" / str(uuid.uuid4())
    run_dir.mkdir(parents=True, exist_ok=True)

    images: list[BlogImage] = []
    for i, item in enumerate(gallery or []):
        img = item.get("image") if isinstance(item, dict) else None
        src_path = img.get("path") if isinstance(img, dict) else None
        caption = item.get("caption") if isinstance(item, dict) else None
        if not src_path:
            continue
        dest = run_dir / f"image_{i + 1}{Path(src_path).suffix or '.png'}"
        shutil.copy(src_path, dest)
        images.append(BlogImage(url=_outputs_url(dest), caption=caption))

    docx_path: str | None = None
    docx_url: str | None = None
    if docx_file:
        src = docx_file if isinstance(docx_file, str) else docx_file.get("path")
        if src and Path(src).exists():
            dest = run_dir / "blog.docx"
            shutil.copy(src, dest)
            docx_path = str(dest)
            docx_url = _outputs_url(dest)

    markdown = preview if isinstance(preview, str) else str(preview or "")
    links: list[BlogLink] = []
    notes: list[str] = []
    word_count = blog_links.count_words(markdown)
    if body.addLinks and markdown.strip():
        try:
            linked = blog_links.add_links(
                markdown,
                topic=body.topic,
                primary_keyword=body.primaryKeyword,
                secondary_keyword=body.secondaryKeyword,
                site_url=body.siteUrl,
                hf_token=body.hfToken,
            )
            markdown = linked.markdown
            links = [BlogLink(**vars(link)) for link in linked.links]
            notes = linked.notes
            if linked.relevanceModel and links:
                notes.append(f"Relevance scored with {linked.relevanceModel}.")
        except Exception as err:  # noqa: BLE001 — links are an extra; never lose the article over them
            notes.append(f"Links were skipped: {err}")
        if docx_path and links:
            try:
                missed = docx_links.add_hyperlinks(docx_path, [(link.anchor, link.url) for link in links])
                if missed:
                    notes.append(f"{len(missed)} link(s) are in the article but not the .docx (anchor split by formatting).")
            except Exception as err:  # noqa: BLE001
                notes.append(f"Couldn't add links to the .docx: {err}")

    item = db.add_item(tool="Blog", title=body.topic, subtitle="Blog article", content=markdown, output_path=docx_path)
    return GenerateBlogResponse(
        title=body.topic,
        markdown=markdown,
        images=images,
        docxPath=docx_path,
        docxUrl=docx_url,
        libraryId=item["id"],
        links=links,
        linkNotes=notes,
        wordCount=word_count,
    )
