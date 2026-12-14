"""Website Builder: reading designs, the model loop, packaging and the endpoints.

No network, browser or model: Chromium, Figma and the HF client are all faked.
"""
import base64
import io
import zipfile
from types import SimpleNamespace

import pytest
from PIL import Image

from app import config, db
from app.websitebuilder import figma, generate, package, render, sources

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _png(w=1600, h=3000, noise=False) -> bytes:
    buf = io.BytesIO()
    img = Image.effect_noise((w, h), 64).convert("RGB") if noise else Image.new("RGB", (w, h), "white")
    img.save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _no_browser(monkeypatch, tmp_path):
    def unavailable(*a, **k):
        raise render.RenderUnavailable("no browser in tests")

    monkeypatch.setattr(render, "render", unavailable)
    monkeypatch.setattr(config, "OUTPUTS_DIR", tmp_path / "outputs")


# --------------------------------------------------------------------------- figma


@pytest.mark.parametrize("url,key,node", [
    ("https://www.figma.com/design/AbC123/Landing?node-id=12-34&t=x", "AbC123", "12:34"),
    ("https://figma.com/file/KEY9/Name?node-id=1%3A2", "KEY9", "1:2"),
    ("https://www.figma.com/proto/PRO/Flow", "PRO", ""),
    ("https://www.figma.com/design/MAIN/branch/BR1/Name", "BR1", ""),
])
def test_figma_link_parsing(url, key, node):
    link = figma.parse_link(url)
    assert (link.file_key, link.node_id) == (key, node)


@pytest.mark.parametrize("url", ["https://example.com/design/x", "https://www.figma.com/board/K/Jam", "https://www.figma.com/"])
def test_figma_link_rejects_non_design_links(url):
    with pytest.raises(figma.FigmaError):
        figma.parse_link(url)


FRAME = {
    "id": "1:2", "type": "FRAME", "name": "Desktop",
    "absoluteBoundingBox": {"x": 100, "y": 50, "width": 1440, "height": 900},
    "layoutMode": "VERTICAL", "itemSpacing": 24, "paddingTop": 64, "paddingRight": 120, "paddingBottom": 64, "paddingLeft": 120,
    "fills": [{"type": "SOLID", "color": {"r": 0.06, "g": 0.09, "b": 0.16, "a": 1}}],
    "children": [
        {"id": "1:3", "type": "TEXT", "name": "Title", "characters": "Ship faster",
         "absoluteBoundingBox": {"x": 220, "y": 114, "width": 600, "height": 64},
         "style": {"fontFamily": "Inter", "fontWeight": 700, "fontSize": 56, "lineHeightPx": 64, "textAlignHorizontal": "LEFT"},
         "fills": [{"type": "SOLID", "color": {"r": 1, "g": 1, "b": 1, "a": 1}}]},
        {"id": "1:4", "type": "RECTANGLE", "name": "Hero image",
         "absoluteBoundingBox": {"x": 220, "y": 200, "width": 600, "height": 400}, "cornerRadius": 16,
         "fills": [{"type": "IMAGE", "imageRef": "ref1", "scaleMode": "FILL"}]},
        {"id": "1:5", "type": "VECTOR", "name": "Arrow", "absoluteBoundingBox": {"x": 220, "y": 620, "width": 24, "height": 24}},
        {"id": "1:6", "type": "FRAME", "name": "Hidden", "visible": False, "absoluteBoundingBox": {}},
    ],
}


def test_figma_read_design_builds_spec_and_assets(monkeypatch):
    calls = []

    def fake_api(path, token, params=None):
        calls.append(path)
        if path == "/files/K/nodes" and params.get("depth") == 1:
            return {"name": "Landing", "nodes": {"1:2": {"document": {"id": "1:2", "type": "FRAME"}}}}
        if path == "/files/K/nodes":
            return {"nodes": {"1:2": {"document": FRAME}}}
        if path == "/files/K/images":
            return {"meta": {"images": {"ref1": "https://s3/ref1"}}}
        if path == "/images/K" and params["format"] == "svg":
            return {"images": {"1:5": "https://s3/arrow.svg"}}
        if path == "/images/K":
            return {"images": {"1:2": "https://s3/frame.png"}}
        raise AssertionError(path)

    monkeypatch.setattr(figma, "_api", fake_api)
    monkeypatch.setattr(figma, "_download", lambda url: (b"<svg/>", "image/svg+xml") if url.endswith(".svg") else (PNG, "image/png"))

    d = figma.read_design("https://www.figma.com/design/K/Landing?node-id=1-2", "figd_x")
    assert d.title == "Landing"
    assert d.frames and d.frames[0][0] == "Desktop"
    assert "assets/images/image-1.png" in d.assets and "assets/icons/arrow.svg" in d.assets
    assert "auto-layout vertical gap 24 pad 64/120/64/120" in d.spec
    assert 'text: "Ship faster"' in d.spec and "Inter 700 56px/64 #FFFFFF" in d.spec
    assert "@120,64" in d.spec  # positions are relative to the frame
    assert "image assets/images/image-1.png (fill)" in d.spec and "radius 16" in d.spec
    assert "icon -> assets/icons/arrow.svg" in d.spec
    assert "Hidden" not in d.spec


def test_figma_needs_a_token():
    with pytest.raises(figma.FigmaError, match="token"):
        figma.read_design("https://www.figma.com/design/K/x", "")


# --------------------------------------------------------------------------- uploads


def test_zip_upload_keeps_assets_and_skips_path_traversal():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("site/index.html", '<html><head><title>Acme</title><link rel="stylesheet" href="css/main.css"></head><body><img src="img/logo.png"></body></html>')
        zf.writestr("site/css/main.css", "body{color:#123456}")
        zf.writestr("site/img/logo.png", PNG)
        zf.writestr("../evil.txt", "nope")
    src = sources.from_upload("mockup.zip", buf.getvalue())
    assert src.title == "Acme"
    assert "img/logo.png" in src.assets
    assert "css/main.css" not in src.assets  # code is rewritten, not copied
    assert "color:#123456" in src.markup  # but the model sees the stylesheet
    assert any("render" in n.lower() for n in src.notes)


def test_inline_base64_images_become_files():
    big = base64.b64encode(_png(64, 64, noise=True)).decode()
    html = f'<html><body><img src="data:image/png;base64,{big}"></body></html>'
    src = sources.from_upload("export.html", html.encode(), kind="claude")
    assert src.kind == "claude"
    assert len(src.assets) == 1
    path = next(iter(src.assets))
    assert path.startswith("assets/embedded/") and path in src.markup
    assert "base64" not in src.markup


def test_upload_rejects_other_files():
    with pytest.raises(sources.SourceError):
        sources.from_upload("notes.txt", b"just text")


# --------------------------------------------------------------------------- generation


def _resp(text, finish="stop"):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text), finish_reason=finish)])


class HTTPError(Exception):
    def __init__(self, status, msg="error"):
        super().__init__(msg)
        self.response = SimpleNamespace(status_code=status)


GOOD = """<<<FILE index.html>>>
<html><head><title>Acme</title></head><body><h1>Ship faster</h1></body></html>
<<<END>>>
<<<FILE styles.css>>>
h1{color:#fff}
<<<END>>>"""


def test_generate_falls_through_unavailable_models_and_continues_truncated_output():
    seen = []
    first, rest = GOOD[:60], GOOD[60:]

    class Client:
        def chat_completion(self, model, messages, **kw):
            seen.append((model, isinstance(messages[1]["content"], list)))
            if model == generate.VISION_MODELS[0]:
                raise HTTPError(400, "Model is not supported by any provider you have enabled")
            if len(messages) == 2:
                return _resp(first, "length")
            return _resp(rest)

    src = sources.DesignSource(kind="figma", title="Acme", spec="- FRAME", screenshots=[("Desktop", _png())])
    out = generate.generate(src, stack="html", instructions="sticky nav", hf_token="hf_x", client=Client())
    assert out.model == generate.VISION_MODELS[1]
    assert seen[1][1] is True  # vision request carried images
    assert set(out.files) == {"index.html", "styles.css"}
    html = out.files["index.html"]
    assert 'name="viewport"' in html and 'href="styles.css"' in html and html.startswith("<!DOCTYPE html>")


def test_generate_stops_on_bad_token():
    class Client:
        def chat_completion(self, **kw):
            raise HTTPError(401)

    src = sources.DesignSource(kind="html", title="x", markup="<html></html>")
    with pytest.raises(generate.GenerationError, match="rejected the token"):
        generate.generate(src, stack="html", instructions="", hf_token="hf_x", client=Client())


def test_parse_files_accepts_fenced_fallback():
    text = "Here you go:\n```html\n<!DOCTYPE html><html><body>Hi</body></html>\n```\n```css\nbody{}\n```"
    files = generate.parse_files(text)
    assert set(files) == {"index.html", "styles.css"}


def test_tall_screenshots_are_tiled():
    tiles = generate.tiles(_png(2880, 20000))
    assert len(tiles) == generate.MAX_TILES
    sizes = [Image.open(io.BytesIO(t)).size for t in tiles]
    assert all(w <= generate.TILE_WIDTH and h <= generate.TILE_HEIGHT for w, h in sizes)


# --------------------------------------------------------------------------- packaging + endpoints


def test_preview_inlines_css_js_and_assets():
    files = {
        "index.html": '<html><head><link rel="stylesheet" href="styles.css"></head><body><img src="assets/a.png"><script src="script.js" defer></script></body></html>',
        "styles.css": ".hero{background:url('assets/a.png')}",
        "script.js": "console.log(1)",
    }
    html = package.preview_html(files, {"assets/a.png": PNG})
    assert "styles.css" not in html and "script.js" not in html
    assert html.count("data:image/png;base64,") == 2
    assert "console.log(1)" in html


def test_build_and_revise_endpoints(monkeypatch):
    from app.routers import website_builder as wb

    db.init_db()

    class Client:
        def __init__(self, text):
            self.text = text

        def chat_completion(self, **kw):
            return _resp(self.text)

    real_generate, real_revise = generate.generate, generate.revise
    monkeypatch.setattr(wb.gen, "generate", lambda src, **kw: real_generate(src, client=Client(GOOD), **kw))
    upload = SimpleNamespace(filename="mock.html", file=io.BytesIO(b"<html><head><title>Acme</title></head><body><h1>Ship faster</h1></body></html>"))
    res = wb.build(source="html", url="", stack="html", instructions="", hfToken="hf_x", figmaToken="", file=upload)

    assert res.title == "Acme" and {f.name for f in res.files} == {"index.html", "styles.css"}
    assert "<style>" in res.previewHtml
    with zipfile.ZipFile(res.zipPath) as zf:
        assert set(zf.namelist()) == {"index.html", "styles.css"}
    assert db.get_item(res.libraryId)["output_path"] == res.zipPath

    revised = GOOD.replace("Ship faster", "Ship much faster").split("<<<FILE styles.css>>>")[0]
    monkeypatch.setattr(wb.gen, "revise", lambda files, instr, **kw: real_revise(files, instr, client=Client(revised), **kw))
    res2 = wb.revise(wb.ReviseRequest(runId=res.runId, instruction="punchier headline", hfToken="hf_x"))
    by_name = {f.name: f.content for f in res2.files}
    assert "Ship much faster" in by_name["index.html"]
    assert by_name["styles.css"].strip() == "h1{color:#fff}"  # untouched file kept
    assert wb.get_run(res.runId).files


def test_build_requires_a_design():
    from fastapi import HTTPException

    from app.routers import website_builder as wb

    with pytest.raises(HTTPException):
        wb.build(source="html", url="", stack="html", instructions="", hfToken="hf_x", figmaToken="", file=None)
