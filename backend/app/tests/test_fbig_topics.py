"""FB + IG Topic Ideas ranking, on a small fake stats file. No network."""
import pytest

from app.fbigtopics import stats as ts

ROW = {"posts": 40, "accounts": 12, "lo": -1.0, "hi": 6.0}
STATS = {"builtAt": "2026-12-12", "angleGloss": {"tips_list": "Tips", "promotion_offer": "A deal"}, "niches": {
    "gaming": {"label": "Gaming", "posts": 2000, "accounts": 500, "window": ["2026-01-01", "2026-12-11"],
               "reliability": {"angles": 0.55, "topics": 0.12},
               "angles": [{**ROW, "angle": "promotion_offer", "lift": 1.0, "score": 0.7, "formats": {}},
                          {**ROW, "angle": "tips_list", "lift": 4.0, "score": 2.7, "formats": {"ig_reel": 1.0}}],
               "topics": [{**ROW, "topic": "game reviews", "variants": [], "angles": ["tips_list"], "lift": 2.0,
                           "score": 1.3, "formats": {"ig_reel": 6.0}},
                          {**ROW, "topic": "patch notes", "variants": [], "angles": [], "lift": 3.0, "score": 2.0,
                           "formats": {}}]}}}


def test_ranks_by_score_and_flags_weak_niches():
    r = ts.suggest(STATS, "gaming")
    assert [a["angle"] for a in r["angles"]] == ["tips_list", "promotion_offer"]
    assert r["angles"][0]["label"] == "Tips"
    assert [t["topic"] for t in r["topics"]] == ["patch notes", "game reviews"]
    assert r["weak"] == {"angles": False, "topics": True}
    assert ts.suggest(STATS, "Gaming")["niche"] == "Gaming"  # label or slug both work


def test_a_format_puts_that_formats_evidence_first():
    r = ts.suggest(STATS, "Gaming", "ig_reel")
    assert [t["topic"] for t in r["topics"]] == ["game reviews", "patch notes"]
    assert r["topics"][0]["formatLift"] == 6.0 and r["topics"][1]["formatLift"] is None


def test_unknown_niche_is_a_readable_error():
    with pytest.raises(ts.TopicIdeasError, match="no data"):
        ts.suggest(STATS, "Pet supplies")
