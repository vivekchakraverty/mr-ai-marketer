"""Blog Writer illustrations: planning, alt text, placement, the .docx and redrawing."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from app.services import blog_images, docx_images

ARTICLE = """# How to price a SaaS product

Pricing is the lever most founders pull last. This guide walks through it.

## Value metrics

Charge for the thing customers value, such as seats or usage.

More about value metrics.

## Free trials

A trial lets people feel the value before paying.

## Annual plans

Discounts for paying yearly improve cash flow.
"""


class FakeClient:
    """Answers like InferenceClient: a JSON plan from chat, a picture from text_to_image."""

    def __init__(self, plan=None, fail_models=(), fail_all=None):
        self.plan = plan
        self.fail_models = set(fail_models)
        self.fail_all = fail_all
        self.drawn: list[tuple[str, str]] = []

    def chat_completion(self, model, messages, **_kw):
        if self.plan is None:
            raise RuntimeError("model not supported by any provider you have enabled")
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.plan))])

    def text_to_image(self, prompt, model, width, height):
        if self.fail_all:
            raise self.fail_all
        if model in self.fail_models:
            raise RuntimeError("model not supported by any provider you have enabled")
        self.drawn.append((prompt, model))
        return Image.new("RGB", (width, height), (40, 90, 160))


def _plan_json(n: int, keyword_in_alt: bool = True) -> str:
    return json.dumps({"images": [
        {"n": i, "prompt": f"scene {i}", "caption": f"Caption {i}.",
         "alt": f"A founder weighing a saas pricing strategy {i}" if keyword_in_alt else f"A whiteboard with arrows {i}"}
        for i in range(1, n + 1)
    ]})


def test_there_are_twelve_styles_with_unique_ids():
    assert len(blog_images.STYLES) == 12
    assert len(blog_images.STYLE_IDS) == 12
    with pytest.raises(blog_images.ImageError):
        blog_images.style("nope")


def test_every_style_asks_for_no_text_in_the_picture():
    for s in blog_images.STYLES:
        assert "no text" in blog_images.full_prompt("a desk", s.id)


@pytest.mark.parametrize(
    "alt, expected",
    [
        ("A founder weighing a SaaS pricing strategy on a whiteboard", "A founder weighing a SaaS pricing strategy on a whiteboard"),
        ("A whiteboard covered in arrows.", "Saas pricing strategy: a whiteboard covered in arrows"),
        ("", "Saas pricing strategy"),
    ],
)
def test_alt_text_names_the_keyword_once(alt, expected):
    assert blog_images.alt_with_keyword(alt, "saas pricing strategy") == expected


def test_long_alt_text_is_trimmed_without_losing_the_keyword():
    alt = "A very long description " * 12 + "with saas pricing strategy at the end"
    out = blog_images.alt_with_keyword(alt, "saas pricing strategy")
    assert len(out) <= blog_images.ALT_LIMIT
    assert blog_images.mentions(out, "saas pricing strategy")


def test_sections_and_spread():
    found = blog_images.sections(ARTICLE)
    assert [h for h, _ in found] == ["", "Value metrics", "Free trials", "Annual plans"]
    picked = blog_images.pick_sections(found, 3)
    assert picked[0][0] == "" and len(picked) == 3
    assert blog_images.pick_sections(found, 9) == found


def test_plan_uses_the_model_and_keeps_the_keyword_in_alt_text():
    plans, note = blog_images.plan(ARTICLE, topic="SaaS pricing", keyword="saas pricing strategy", count=3,
                                   hf_token="x", client=FakeClient(_plan_json(3, keyword_in_alt=False)))
    assert note == ""
    assert [p.prompt for p in plans] == ["scene 1", "scene 2", "scene 3"]
    assert all(blog_images.mentions(p.alt, "saas pricing strategy") for p in plans)


def test_plan_falls_back_to_the_headings_when_no_model_answers():
    plans, note = blog_images.plan(ARTICLE, topic="SaaS pricing", keyword="saas pricing strategy", count=2,
                                   hf_token="x", client=FakeClient(plan=None))
    assert len(plans) == 2 and "headings" in note
    assert all(p.caption and blog_images.mentions(p.alt, "saas pricing strategy") for p in plans)


def test_illustrate_places_each_picture_under_its_section(tmp_path):
    client = FakeClient(_plan_json(3))
    result = blog_images.illustrate(
        ARTICLE, topic="SaaS pricing", keyword="saas pricing strategy", style_id="watercolor", count=3,
        hf_token="x", folder=tmp_path, url_for=lambda p: f"/outputs/blog/run/{p.name}", client=client,
    )
    assert len(result.images) == 3 and not result.notes
    assert all("watercolour painting" in prompt for prompt, _ in client.drawn)
    md = result.markdown
    # Opening picture after the first paragraph, the rest after their section's first paragraph.
    assert md.index("Pricing is the lever") < md.index("![") < md.index("## Value metrics")
    figure = blog_images.figure_markdown(result.images[1].url, result.images[1].alt, result.images[1].caption)
    assert figure in md
    assert md.index(result.images[1].url) > md.index(result.images[1].heading)
    for img in result.images:
        assert Path(img.path).exists() and img.path.endswith(".jpg")
        assert f'"{img.caption}"' in md and f"*{img.caption}*" in md


def test_a_model_without_a_provider_falls_through_to_the_next(tmp_path):
    client = FakeClient(_plan_json(1), fail_models={blog_images.IMAGE_MODELS[0]})
    result = blog_images.illustrate(
        ARTICLE, topic="t", keyword="k", style_id="photo", count=1, hf_token="x",
        folder=tmp_path, url_for=lambda p: p.name, client=client,
    )
    assert result.images[0].model == blog_images.IMAGE_MODELS[1]


def test_a_rejected_token_is_reported_not_retried_on_every_model(tmp_path):
    err = RuntimeError("401")
    err.response = SimpleNamespace(status_code=401)
    client = FakeClient(_plan_json(2), fail_all=err)
    result = blog_images.illustrate(
        ARTICLE, topic="t", keyword="k", style_id="photo", count=2, hf_token="x",
        folder=tmp_path, url_for=lambda p: p.name, client=client,
    )
    assert result.images == [] and result.markdown == ARTICLE
    assert "rejected the token" in result.notes[0]


def test_brackets_and_quotes_cannot_break_the_markdown():
    md = blog_images.figure_markdown("/outputs/x.jpg", 'A [draft] plan', 'He said "go"')
    assert md.startswith("![A (draft) plan](/outputs/x.jpg \"He said \\\"go\\\"\")")


def test_docx_gets_pictures_with_captions_and_alt_text(tmp_path):
    from docx import Document

    path = tmp_path / "blog.docx"
    doc = Document()
    doc.add_heading("How to price a SaaS product", 0)
    doc.add_paragraph("Pricing is the lever.")
    doc.add_heading("Free trials", 2)
    doc.add_paragraph("A trial lets people feel the value.")
    doc.add_paragraph("Second paragraph.")
    doc.save(path)
    pic = tmp_path / "p.jpg"
    Image.new("RGB", (64, 36), (1, 2, 3)).save(pic)

    missed = docx_images.add_images(str(path), [
        {"path": str(pic), "heading": "Free trials", "caption": "Trials convert.", "alt": "saas pricing strategy trial"},
        {"path": str(pic), "heading": "Missing", "caption": "Lost.", "alt": "x"},
    ])
    assert missed == ["Missing"]
    texts = [p.text for p in Document(path).paragraphs]
    assert texts.index("Trials convert.") == texts.index("A trial lets people feel the value.") + 2
    assert texts[-1] == "Lost."
    import zipfile

    xml = zipfile.ZipFile(path).read("word/document.xml").decode()
    assert 'descr="saas pricing strategy trial"' in xml

    new = tmp_path / "n.jpg"
    Image.new("RGB", (64, 36), (200, 2, 3)).save(new)
    assert docx_images.replace_image(str(path), pic.read_bytes(), str(new), alt="saas pricing strategy desk", caption="Desks convert.")
    blobs = [p.blob for p in Document(path).part.package.iter_parts() if p.content_type.startswith("image/")]
    assert new.read_bytes() in blobs and pic.read_bytes() not in blobs
    xml = zipfile.ZipFile(path).read("word/document.xml").decode()
    assert 'descr="saas pricing strategy desk"' in xml and 'descr="saas pricing strategy trial"' not in xml
    texts = [p.text for p in Document(path).paragraphs]
    assert "Desks convert." in texts and "Trials convert." not in texts and "Lost." not in texts
    assert not docx_images.replace_image(str(path), b"nope", str(new))


def test_redraw_swaps_the_figure_in_the_saved_article(tmp_path, monkeypatch, app_db):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app import config, db
    from app.routers import blog_writer

    # Only this router: app.main pulls in optional dependencies CI doesn't install.
    app = FastAPI()
    app.include_router(blog_writer.router)

    monkeypatch.setattr(config, "OUTPUTS_DIR", tmp_path)
    run = tmp_path / "blog" / "run1"
    run.mkdir(parents=True)
    old = run / "image_k-1.jpg"
    Image.new("RGB", (64, 36)).save(old)
    old_url = "/outputs/blog/run1/image_k-1.jpg"
    article = ARTICLE + "\n" + blog_images.figure_markdown(old_url, "Old alt k", "Old caption.") + "\n\nAfter.\n"
    item = db.add_item(tool="Blog", title="t", subtitle="Blog article", content=article)
    monkeypatch.setattr(blog_images, "draw", lambda prompt, style_id, token, client=None: (Image.new("RGB", (64, 36), (9, 9, 9)), "m"))

    client = TestClient(app)
    headers = {}
    r = client.post("/blog-writer/images/redraw", headers=headers, json={
        "url": old_url, "prompt": "a calmer scene", "style": "minimal", "caption": "New caption.",
        "alt": "A calm desk", "keyword": "saas pricing", "libraryId": item["id"], "hfToken": "x",
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["image"]["url"] == "/outputs/blog/run1/image_k-1-r2.jpg"
    assert body["image"]["alt"] == "Saas pricing: a calm desk"
    saved = db.get_item(item["id"])["content"]
    assert old_url not in saved and "*New caption.*" in saved and "*Old caption.*" not in saved
    assert saved.endswith("After.\n")

    bad = client.post("/blog-writer/images/redraw", headers=headers, json={"url": "/outputs/elsewhere.jpg", "prompt": "x", "style": "minimal"})
    assert bad.status_code == 404
    assert blog_writer.image_styles()[0].id == "photo"


def test_figures_stand_apart_from_the_paragraphs_around_them():
    # Without a blank line after it, "*caption*" merges into the next paragraph.
    art = "# T\n\nIntro.\n\n## A\n\nFirst.\n\nSecond.\n\n## B\n\nOnly.\n"
    imgs = [
        blog_images.ArticleImage(url=f"/u{i}.jpg", path="", heading=h, prompt="", caption=f"Cap {i}.", alt="a", style="flat", model="m")
        for i, h in enumerate(["", "A", "B"])
    ]
    out = blog_images.place(art, imgs)
    for i in range(3):
        assert f"\n\n![a](/u{i}.jpg" in out
    assert "*Cap 0.*\n\n## A" in out and "*Cap 1.*\n\nSecond." in out and out.endswith("*Cap 2.*\n")
    assert "\n\n\n" not in out


@pytest.mark.parametrize(
    "prompt, kept, gone",
    [
        ("A key unlocking a vault of value markers like time saved and revenue gained, glowing warmly", "A key unlocking a vault", "time saved"),
        ("Three shelves with growing plants, each labeled with a plan name, under soft light", "Three shelves", "labeled"),
        ('A shop window with a sign saying "Open", at dusk', "A shop window", "Open"),
    ],
)
def test_prompts_lose_what_would_be_drawn_as_lettering(prompt, kept, gone):
    out = blog_images.scrub(prompt)
    assert kept in out and gone not in out
    assert blog_images.scrub("A tidy desk by a window.") == "A tidy desk by a window."
