"""Write a generated site to disk, zip it, and build a single-file preview.

Layout of a run, under OUTPUTS_DIR/website/<run id>/:
  site/            index.html, styles.css, script.js, assets/...  (what gets deployed)
  website.zip      the same, zipped
  design-N.png     the design screenshots, for side-by-side comparison
  manifest.json    title, source, stack, model, file list: what a revision starts from

The preview is index.html with its CSS, JS and assets inlined as data URIs. The app
shows it in a sandboxed <iframe srcdoc>, which can't fetch the backend's token-protected
/outputs files on its own.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import re
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .. import config

MAX_INLINE_ASSET = 3 * 1024 * 1024


@dataclass
class Run:
    id: str
    dir: Path

    @property
    def site(self) -> Path:
        return self.dir / "site"

    @property
    def zip_path(self) -> Path:
        return self.dir / "website.zip"


def runs_root() -> Path:
    return config.OUTPUTS_DIR / "website"


def new_run() -> Run:
    rid = uuid.uuid4().hex
    d = runs_root() / rid
    d.mkdir(parents=True, exist_ok=True)
    return Run(rid, d)


def open_run(run_id: str) -> Run:
    if not re.fullmatch(r"[0-9a-f]{32}", run_id or ""):
        raise FileNotFoundError(run_id)
    d = runs_root() / run_id
    if not (d / "manifest.json").exists():
        raise FileNotFoundError(run_id)
    return Run(run_id, d)


def _safe_rel(path: str) -> str | None:
    parts = [p for p in path.replace("\\", "/").split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        return None
    return "/".join(parts)


def write_site(run: Run, files: dict[str, str], assets: dict[str, bytes]) -> None:
    run.site.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (run.site / name).write_text(text, encoding="utf-8")
    for path, data in assets.items():
        rel = _safe_rel(path)
        if not rel or rel in files:
            continue
        target = run.site / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    run.zip_path.unlink(missing_ok=True)
    with zipfile.ZipFile(run.zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(run.site.rglob("*")):
            if f.is_file():
                zf.write(f, f.relative_to(run.site).as_posix())


def read_site(run: Run) -> tuple[dict[str, str], dict[str, bytes]]:
    files, assets = {}, {}
    for f in run.site.rglob("*"):
        if not f.is_file():
            continue
        rel = f.relative_to(run.site).as_posix()
        if rel in ("index.html", "styles.css", "script.js"):
            files[rel] = f.read_text(encoding="utf-8", errors="replace")
        else:
            assets[rel] = f.read_bytes()
    return files, assets


def preview_html(files: dict[str, str], assets: dict[str, bytes]) -> str:
    html = files.get("index.html", "")
    css = files.get("styles.css", "")
    js = files.get("script.js", "")

    uris = {}
    for path, data in assets.items():
        if len(data) > MAX_INLINE_ASSET:
            continue
        mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
        uris[path] = f"data:{mime};base64,{base64.b64encode(data).decode()}"

    def swap(text: str) -> str:
        # Longest paths first, so "assets/a.png" never clobbers part of "assets/a.png.webp".
        for path in sorted(uris, key=len, reverse=True):
            text = re.sub(rf"(?<=[\"'(=\s])(\./)?{re.escape(path)}(?=[\"')\s?#])", lambda _m, u=uris[path]: u, text)
        return text

    if css:
        style = f"<style>\n{swap(css)}\n</style>"
        html, n = re.subn(r"<link[^>]+href=[\"'](\./)?styles\.css[\"'][^>]*>", lambda _m: style, html, flags=re.I)
        if not n:
            html = re.sub(r"</head>", lambda _m: style + "\n</head>", html, count=1, flags=re.I)
    if js:
        script = f"<script>\n{js}\n</script>"
        html, n = re.subn(r"<script[^>]+src=[\"'](\./)?script\.js[\"'][^>]*>\s*</script>", lambda _m: script, html, flags=re.I)
        if not n:
            html = re.sub(r"</body>", lambda _m: script + "\n</body>", html, count=1, flags=re.I)
    return swap(html)


def save_manifest(run: Run, manifest: dict) -> None:
    (run.dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def load_manifest(run: Run) -> dict:
    return json.loads((run.dir / "manifest.json").read_text(encoding="utf-8"))


def outputs_url(path: Path) -> str:
    return "/outputs/" + path.resolve().relative_to(config.OUTPUTS_DIR.resolve()).as_posix()
