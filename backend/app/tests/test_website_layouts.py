"""Website Builder layouts: the 24 presets, the research rules and the layout checker. No GPU."""
from __future__ import annotations

import json

import pytest

from app.services import website_builder as wb
from app.services import website_layouts as L

BRIEF = {"businessName": "Tide Coffee", "description": "Beach-side roaster", "goal": "order beans"}


def test_there_are_24_presets_built_only_from_known_parts():
    assert len(L.LAYOUTS) == 24
    assert len({l["id"] for l in L.LAYOUTS}) == 24 and L.CUSTOM_ID not in L.LAYOUTS_BY_ID
    for layout in L.LAYOUTS:
        for s in layout["sections"]:
            assert s["kind"] in wb.KINDS, (layout["id"], s)
            assert not s["variant"] or s["variant"] in L.VARIANTS[s["kind"]], (layout["id"], s)
        assert layout["name"] and layout["bestFor"] and layout["why"]


@pytest.mark.parametrize("layout", L.LAYOUTS, ids=lambda l: l["id"])
def test_every_preset_passes_its_own_research_rules(layout):
    assert L.check_layout(layout["sections"]) == []


def test_every_section_kind_still_fits_one_zerogpu_call():
    assert all(k.tokens <= wb.ONE_CALL_TOKENS for k in wb.KINDS.values())


def test_every_rule_is_graded_and_sourced():
    for r in L.RULES:
        assert r["evidence"] in ("strong", "moderate", "practice"), r["id"]
        assert r["sources"] and all(s["url"].startswith("https://") for s in r["sources"]), r["id"]
        assert r["prompt"] and r["kinds"]


@pytest.mark.parametrize("kinds,rule", [
    (["hero", "features", "cta", "footer"], "logo-left-visible-nav"),
    (["navbar", "features", "hero", "cta", "footer"], "first-screen"),
    (["navbar", "hero", "features", "about", "footer"], "first-screen"),
    (["navbar", "hero", "testimonials", "cta"], "footer-contact"),
    (["navbar", "hero", "features", "pricing", "footer"], "proof-near-action"),
    (["navbar", "hero", "testimonials", "features", "about", "pricing", "footer"], "proof-near-action"),
    (["navbar", "hero", "hero", "testimonials", "cta", "footer"], "simple-familiar"),
    (["navbar", "hero"] + ["features"] * 8 + ["testimonials", "cta", "footer"], "simple-familiar"),
])
def test_the_checker_catches_what_the_research_warns_about(kinds, rule):
    warnings = L.check_layout([{"kind": k, "variant": ""} for k in kinds])
    assert rule in {w["rule"] for w in warnings}
    assert all(w["evidence"] in ("strong", "moderate", "practice") and w["message"] for w in warnings)


def test_a_form_hero_counts_as_the_action():
    sections = [{"kind": k, "variant": v} for k, v in
                [("navbar", ""), ("hero", "waitlist"), ("features", ""), ("footer", "")]]
    assert L.check_layout(sections) == []


def test_a_preset_fixes_the_sections_whatever_the_model_returns():
    """The model drops, reorders and invents sections; the picked layout still wins."""
    raw = {"siteName": "Tide", "sections": [
        {"kind": "faq", "heading": "Questions", "items": ["How fresh?"]},
        {"kind": "hero", "heading": "Coffee that tastes like a day off", "variant": "centered"},
        {"kind": "gallery", "heading": "Not in this layout"},
    ]}
    skel = L.skeleton("local-service")
    plan = wb.normalize_plan(raw, BRIEF, skel, "local-service")
    assert [s["kind"] for s in plan["sections"]] == [s["kind"] for s in skel]
    hero = plan["sections"][1]
    assert hero["heading"] == "Coffee that tastes like a day off" and hero["variant"] == "local"
    assert plan["layoutId"] == "local-service" and plan["warnings"] == []


def test_the_plan_prompt_pins_a_preset_but_lets_custom_choose():
    _, pinned, _ = wb.plan_prompt(BRIEF, skeleton=L.skeleton("restaurant"))
    assert "EXACTLY these sections" in pinned and "navbar, hero, menu, about" in pinned
    _, free, _ = wb.plan_prompt(BRIEF)
    assert "Use 5 to 9 sections" in free and "just before pricing" in free


def test_section_prompts_carry_the_variant_and_the_research():
    plan = wb.normalize_plan({"sections": []}, BRIEF, L.skeleton("b2b-enterprise"), "b2b-enterprise")
    hero = next(s for s in plan["sections"] if s["kind"] == "hero")
    _, user, _ = wb.section_prompt(plan, hero)
    assert "lead-capture hero" in user
    assert "single column" in user                      # single-column-forms
    assert "left column" in user                        # attention-left
    assert "visible without scrolling" in user          # first-screen
    faq = next(s for s in plan["sections"] if s["kind"] == "faq")
    assert "<details>" in wb.section_prompt(plan, faq)[1]


def test_custom_plans_are_checked_too():
    plan = wb.normalize_plan({"sections": [{"kind": "hero"}, {"kind": "features"}, {"kind": "pricing"}]}, BRIEF)
    assert plan["layoutId"] == "custom"
    rules = {w["rule"] for w in plan["warnings"]}
    assert {"logo-left-visible-nav", "footer-contact", "proof-near-action"} <= rules


def test_plan_call_uses_the_chosen_layout(monkeypatch):
    calls = []

    def fake(space_id, token, system, user, max_new_tokens):
        calls.append(user)
        return {"text": json.dumps({"siteName": "Tide", "sections": [{"kind": "hero", "heading": "Hi"}]}),
                "finish_reason": "stop"}

    monkeypatch.setattr(wb, "complete", fake)
    plan = wb.make_plan("me/s", "t", BRIEF, layout_id="newsletter")
    assert [s["kind"] for s in plan["sections"]] == ["navbar", "hero", "about", "testimonials", "cta", "footer"]
    assert "EXACTLY" in calls[0]


def test_layouts_endpoint_serves_the_catalog():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routers import website_builder as router

    app = FastAPI()
    app.include_router(router.router)
    body = TestClient(app).get("/website-builder/layouts").json()
    assert len(body["layouts"]) == 24 and len(body["rules"]) == len(L.RULES)
    assert "form" in body["variants"]["hero"]
