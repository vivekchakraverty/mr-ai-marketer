"""Website Builder: implement a design (HTML mockup, Claude Design, Figma) as website code."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from .. import db
from ..services.genqueue import queue_slot
from ..websitebuilder import generate as gen
from ..websitebuilder import package, sources

router = APIRouter(prefix="/website-builder", tags=["website-builder"])

SOURCE_LABELS = {"html": "HTML mockup", "claude": "Claude Design", "url": "Mockup link", "figma": "Figma"}


class SiteFile(BaseModel):
    name: str
    content: str


class BuildResponse(BaseModel):
    runId: str
    title: str
    source: str
    stack: str
    model: str
    files: list[SiteFile]
    assets: list[str]
    previewHtml: str
    designImages: list[str]
    zipPath: str
    zipUrl: str
    sitePath: str
    notes: list[str]
    libraryId: str


def _summary(title: str, source: str, stack: str, model: str, files: dict[str, str], assets: list[str]) -> str:
    lines = [
        f"# {title}",
        "",
        f"Website built from a **{SOURCE_LABELS.get(source, source)}** design as **{'Tailwind HTML' if stack == 'tailwind' else 'HTML + CSS'}** by `{model}`.",
        "",
        "Files:",
        *[f"- `{name}` ({len(body.splitlines())} lines)" for name, body in files.items()],
    ]
    if assets:
        lines.append(f"- {len(assets)} asset file(s) under `assets/`")
    return "\n".join(lines)


def _respond(run: package.Run, manifest: dict, files: dict[str, str], assets: dict[str, bytes], notes: list[str], library_id: str) -> BuildResponse:
    return BuildResponse(
        runId=run.id,
        title=manifest["title"],
        source=manifest["source"],
        stack=manifest["stack"],
        model=manifest["model"],
        files=[SiteFile(name=n, content=c) for n, c in files.items()],
        assets=sorted(assets),
        previewHtml=package.preview_html(files, assets),
        designImages=[package.outputs_url(run.dir / name) for name in manifest.get("designImages", [])],
        zipPath=str(run.zip_path),
        zipUrl=package.outputs_url(run.zip_path),
        sitePath=str(run.site),
        notes=notes,
        libraryId=library_id,
    )


def _read_source(source: str, upload: UploadFile | None, url: str, figma_token: str) -> sources.DesignSource:
    if source not in SOURCE_LABELS:
        raise HTTPException(status_code=400, detail="Unknown design source.")
    if source == "figma":
        if not url.strip():
            raise HTTPException(status_code=400, detail="Paste the Figma link.")
        return sources.from_figma(url, figma_token)
    if upload is not None and upload.filename:
        data = upload.file.read(sources.MAX_UPLOAD_BYTES + 1)
        return sources.from_upload(upload.filename, data, kind="claude" if source == "claude" else "html")
    if url.strip():
        return sources.from_url(url, kind="claude" if source == "claude" else "url")
    raise HTTPException(status_code=400, detail="Upload the mockup file or paste its link.")


@router.post("/build", response_model=BuildResponse, dependencies=[Depends(queue_slot("model"))])
def build(
    source: str = Form(...),
    url: str = Form(""),
    stack: str = Form("html"),
    instructions: str = Form(""),
    hfToken: str = Form(""),
    figmaToken: str = Form(""),
    file: UploadFile | None = File(None),
) -> BuildResponse:
    if stack not in gen.STACKS:
        raise HTTPException(status_code=400, detail="Unknown stack.")
    if not hfToken.strip():
        raise HTTPException(status_code=400, detail="Please connect your Hugging Face account.")
    try:
        src = _read_source(source, file, url, figmaToken)
        result = gen.generate(src, stack=stack, instructions=instructions, hf_token=hfToken)
    except sources.SourceError as err:
        raise HTTPException(status_code=err.status, detail=str(err)) from err
    except gen.GenerationError as err:
        raise HTTPException(status_code=err.status, detail=str(err)) from err

    run = package.new_run()
    package.write_site(run, result.files, src.assets)
    design_images = []
    for i, (_label, png) in enumerate(src.screenshots[:3], 1):
        name = f"design-{i}.png"
        (run.dir / name).write_bytes(png)
        design_images.append(name)
    title = src.title or "Website"
    manifest = {"title": title, "source": source, "stack": stack, "model": result.model,
                "designImages": design_images, "origin": src.origin_url, "revisions": 0}
    package.save_manifest(run, manifest)

    item = db.add_item(tool="Website", title=title, subtitle=f"Website · {SOURCE_LABELS[source]}",
                       content=_summary(title, source, stack, result.model, result.files, list(src.assets)),
                       output_path=str(run.zip_path))
    manifest["libraryId"] = item["id"]
    package.save_manifest(run, manifest)
    return _respond(run, manifest, result.files, src.assets, src.notes + result.notes, item["id"])


class ReviseRequest(BaseModel):
    runId: str
    instruction: str
    hfToken: str = ""


@router.post("/revise", response_model=BuildResponse, dependencies=[Depends(queue_slot("model"))])
def revise(body: ReviseRequest) -> BuildResponse:
    if not body.instruction.strip():
        raise HTTPException(status_code=400, detail="Say what to change.")
    try:
        run = package.open_run(body.runId)
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail="That build no longer exists.") from err
    manifest = package.load_manifest(run)
    files, assets = package.read_site(run)
    try:
        result = gen.revise(files, body.instruction, hf_token=body.hfToken)
    except gen.GenerationError as err:
        raise HTTPException(status_code=err.status, detail=str(err)) from err
    package.write_site(run, result.files, {})
    manifest["revisions"] = int(manifest.get("revisions", 0)) + 1
    manifest["model"] = result.model
    package.save_manifest(run, manifest)
    library_id = manifest.get("libraryId", "")
    if library_id and db.get_item(library_id):
        db.update_item(library_id, content=_summary(manifest["title"], manifest["source"], manifest["stack"],
                                                     result.model, result.files, list(assets)))
    return _respond(run, manifest, result.files, assets, result.notes, library_id)


@router.get("/runs/{run_id}", response_model=BuildResponse)
def get_run(run_id: str) -> BuildResponse:
    if not re.fullmatch(r"[0-9a-f]{32}", run_id):
        raise HTTPException(status_code=404, detail="Not found.")
    try:
        run = package.open_run(run_id)
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail="That build no longer exists.") from err
    manifest = package.load_manifest(run)
    files, assets = package.read_site(run)
    return _respond(run, manifest, files, assets, [], manifest.get("libraryId", ""))
