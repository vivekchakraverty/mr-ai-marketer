"""Website Builder: the work breakdown, plan parsing, HTML cleanup and assembly. No GPU, no network."""
from __future__ import annotations

import json

import pytest

from app.services import website_pages as wb

BRIEF = {"businessName": "Tide Coffee", "description": "Beach-side coffee roaster", "audience": "surfers",
         "goal": "order beans", "style": "warm, playful"}


def test_every_unit_fits_one_zerogpu_call():
    """The point of the design: no plan, section or rewrite asks for more than one call can write.

    At the Space's default planning rate (25 tok/s, 60 s cap, 16 s fixed) one call can promise
    1100 tokens. Every kind's budget, and its rewrite budget, must sit at or under that.
    """
    one_call = int((60 - 12 - 4) * 25)
    assert wb.ONE_CALL_TOKENS == one_call
    _, _, plan_tokens = wb.plan_prompt(BRIEF)
    assert plan_tokens <= one_call
    for name, kind in wb.KINDS.items():
        assert kind.tokens <= one_call, name
        _, _, revise_tokens = wb.revise_prompt({"siteName": "x", "color": "indigo"}, {"kind": name}, "<section></section>", "x")
        assert revise_tokens <= one_call, name


def test_long_lists_are_split_into_one_call_sections():
    raw = {"siteName": "Tide", "color": "teal", "sections": [
        {"kind": "navbar"}, {"kind": "hero"},
        {"kind": "features", "items": [f"F{i}" for i in range(9)]},
        {"kind": "faq", "items": [f"Q{i}" for i in range(5)]},
        {"kind": "footer"},
    ]}
    plan = wb.normalize_plan(raw, BRIEF)
    features = [s for s in plan["sections"] if s["kind"] == "features"]
    assert [len(s["items"]) for s in features] == [4, 4, 1]
    assert [s["continued"] for s in features] == [False, True, True]
    assert all(s["parts"] == 3 for s in features)
    faq = [s for s in plan["sections"] if s["kind"] == "faq"]
    assert len(faq) == 1 and faq[0]["parts"] == 1
    assert len({s["id"] for s in plan["sections"]}) == len(plan["sections"])


def test_unparseable_plan_falls_back_to_the_default_outline():
    plan = wb.normalize_plan(wb._extract_json("Sure! Here is a plan: nothing useful"), BRIEF)
    assert [s["kind"] for s in plan["sections"]] == wb.DEFAULT_SECTIONS
    assert plan["siteName"] == "Tide Coffee" and plan["color"] == "indigo"


def test_plan_json_is_found_inside_chatter_and_fences():
    text = 'Here you go:\n```json\n{"siteName": "Tide {Co}", "color": "TEAL", "sections": [' \
           '{"kind":"hero"},{"kind":"bogus"},{"kind":"cta"},{"kind":"footer","items":["ignored"]}]}\n```'
    plan = wb.normalize_plan(wb._extract_json(text), BRIEF)
    assert plan["siteName"] == "Tide {Co}" and plan["color"] == "teal"
    assert [s["kind"] for s in plan["sections"]] == ["hero", "cta", "footer"]
    assert plan["sections"][2]["items"] == []


def test_section_html_is_reduced_to_one_safe_element():
    reply = ("Here's the section:\n```html\n<html><body><section id=\"hero\" onclick=\"steal()\">"
             "<a href=\"javascript:alert(1)\">Go</a><script>alert(1)</script>"
             "<img src=x onerror='bad()'><svg/onload=bad()></svg></section></body></html>\n```\nHope that helps")
    out, complete = wb.clean_section_html(reply, "hero")
    assert complete
    assert out.startswith('<section id="hero"') and out.endswith("</section>")
    for bad in ("onclick", "onload", "onerror", "javascript:", "<script", "<body", "<html", "Hope"):
        assert bad not in out


def test_unclosed_section_is_reported_incomplete():
    out, complete = wb.clean_section_html('<section id="faq"><details><summary>Q', "faq")
    assert out and not complete


def test_section_marker_is_added_once_even_on_a_rewrite():
    body, _ = wb.clean_section_html('<section data-section-id="old" id="cta"><p>x</p></section>', "cta")
    tagged = wb.tag_section(body, "s-1")
    assert tagged.count("data-section-id") == 1 and 'data-section-id="s-1"' in tagged


class FakeSpace:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, space_id, hf_token, system, user, max_new_tokens):
        self.calls.append({"user": user, "tokens": max_new_tokens})
        return self.replies.pop(0)


def _plan():
    return wb.normalize_plan({"siteName": "Tide", "sections": [
        {"kind": "navbar"}, {"kind": "hero", "heading": "Fresh roast"}, {"kind": "footer"}]}, BRIEF)


def test_a_cut_off_section_is_retried_once_as_a_smaller_unit(monkeypatch):
    plan = _plan()
    hero = plan["sections"][1]
    fake = FakeSpace([
        {"text": '<section id="hero"><h1>Fresh', "finish_reason": "length", "seconds": 40},
        {"text": '<section id="hero"><h1>Fresh roast</h1></section>', "finish_reason": "stop", "seconds": 12},
    ])
    monkeypatch.setattr(wb, "complete", fake)
    res = wb.write_section("me/space", "tok", plan, hero["id"])
    assert res["complete"] and res["calls"] == 2 and res["seconds"] == 52
    assert fake.calls[1]["tokens"] < fake.calls[0]["tokens"]
    assert "SHORT" in fake.calls[1]["user"]


def test_a_section_that_never_fits_becomes_a_placeholder(monkeypatch):
    plan = _plan()
    hero = plan["sections"][1]
    cut = {"text": '<section id="hero"><h1>Fre', "finish_reason": "time", "seconds": 55}
    monkeypatch.setattr(wb, "complete", FakeSpace([cut, cut]))
    res = wb.write_section("me/space", "tok", plan, hero["id"])
    assert not res["complete"] and res["calls"] == 2
    assert "Rewrite with AI" in res["html"] and f'data-section-id="{hero["id"]}"' in res["html"]


def test_plan_call_uses_one_completion(monkeypatch):
    reply = {"text": json.dumps({"siteName": "Tide", "color": "rose", "sections": [
        {"kind": "navbar"}, {"kind": "hero"}, {"kind": "features", "items": ["a", "b"]}, {"kind": "footer"}]}),
        "finish_reason": "stop"}
    fake = FakeSpace([reply])
    monkeypatch.setattr(wb, "complete", fake)
    plan = wb.make_plan("me/space", "tok", BRIEF, voice="Short sentences. No jargon.")
    assert len(fake.calls) == 1 and "No jargon" in fake.calls[0]["user"]
    assert plan["color"] == "rose" and len(plan["sections"]) == 4


def test_unknown_section_is_refused():
    with pytest.raises(wb.WebsiteBuilderError):
        wb.find_section(_plan(), "nope")


def test_document_is_standalone_and_scrubbed():
    doc = wb.assemble_document("Tide <Coffee>", '<section data-section-id="s-1" onclick="x()"><script>bad()</script>Hi</section>',
                               css=".a{color:red}</style><script>x</script>")
    assert doc.startswith("<!DOCTYPE html>") and "<title>Tide &lt;Coffee&gt;</title>" in doc
    assert "onclick" not in doc and "bad()" not in doc and "data-section-id" not in doc
    assert doc.count("</style>") == 1
    assert wb.TAILWIND_CDN in doc


def test_save_endpoint_writes_index_html_and_files_it(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from fastapi import FastAPI

    from app import config, db
    from app.routers import website_pages as router

    monkeypatch.setattr(config, "OUTPUTS_DIR", tmp_path)
    db.init_db()
    app = FastAPI()
    app.include_router(router.router)
    res = TestClient(app).post("/website-pages/save", json={"title": "Tide Coffee", "html": "<section>Hi</section>"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["url"].startswith("/outputs/websites/tide-coffee-") and body["url"].endswith("/index.html")
    assert (tmp_path / body["url"][len("/outputs/"):]).read_text(encoding="utf-8") == body["document"]
    # The Library opens items as text, so it gets a summary rather than a page of raw HTML.
    item = db.get_item(body["libraryId"])
    assert item["content"].startswith("# Tide Coffee") and "<section" not in item["content"]


def test_generation_refuses_clearly_without_a_space(monkeypatch):
    from fastapi.testclient import TestClient
    from fastapi import FastAPI

    from app import config
    from app.routers import website_pages as router

    monkeypatch.setattr(config, "WEBSITE_BUILDER_SPACE", "")
    app = FastAPI()
    app.include_router(router.router)
    res = TestClient(app).post("/website-pages/plan", json={"description": "x", "hfToken": "t"})
    assert res.status_code == 400 and "Set it up for me" in res.json()["detail"]


def test_an_edited_outline_is_resplit_without_duplicating_parts():
    """The user lengthens a list that was already split: parts fold back, then split again."""
    plan = wb.normalize_plan({"sections": [{"kind": "hero"}, {"kind": "features", "items": list("abcde")},
                                           {"kind": "footer"}]}, BRIEF)
    features = [s for s in plan["sections"] if s["kind"] == "features"]
    assert [s["items"] for s in features] == [list("abcd"), ["e"]]
    features[1]["items"] += ["f", "g", "h", "i"]
    again = wb.normalize_plan(plan, plan["brief"])
    features = [s for s in again["sections"] if s["kind"] == "features"]
    assert [s["items"] for s in features] == [list("abcd"), list("efgh"), ["i"]]
    assert [s["continued"] for s in features] == [False, True, True]
    assert len({s["id"] for s in again["sections"]}) == len(again["sections"])
    assert again["sections"][0]["id"] == plan["sections"][0]["id"]
