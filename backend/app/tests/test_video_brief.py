"""Video Brief's app-side logic: examples, prompt, and picking the best draft. No GPU or network."""
import json

from app.videobrief import briefs


def _pool():
    rows = [
        {"niche": "Fitness & wellness", "kind": "Instagram Reel", "topic": "protein, breakfast, oats",
         "brief": json.dumps({"subject": "oat bowl", "short_prompt": "protein oats"})},
        {"niche": "Fitness & wellness", "kind": "Instagram Reel", "topic": "leg day, squats",
         "brief": json.dumps({"subject": "squats", "short_prompt": "gym"})},
        {"niche": "Restaurants & cafes", "kind": "Instagram Reel", "topic": "protein, breakfast, cafe",
         "brief": json.dumps({"subject": "cafe", "short_prompt": "breakfast"})},
        {"niche": "Gaming", "kind": "Instagram Reel", "topic": "broken", "brief": "not json"},
    ]
    return briefs.parse_pool("\n".join(json.dumps(r) for r in rows))


GOOD = {
    "prompt": " ".join(["word"] * 50) + " vertical 9:16", "short_prompt": "s", "hook": "h", "subject": "s",
    "setting": "s", "people": "p", "style": "s", "lighting": "l", "palette": "p", "pacing": "p",
    "on_screen_text": ["a"], "shots": [{"time": "0-5s", "shot": "a"}, {"time": "5-20s", "shot": "b"}],
    "negative_prompt": "blurry",
}


def test_pool_skips_bad_rows_and_picks_same_niche_by_topic():
    pool = _pool()
    assert len(pool) == 3
    got = briefs.pick_examples(pool, "fitness_wellness", "Instagram Reel", "high protein breakfast", k=2)
    assert [e["topic"] for e in got] == ["protein, breakfast, oats", "leg day, squats"]  # niche id matches label
    assert briefs.pick_examples(pool, "Pet supplies", "Instagram Reel", "breakfast", k=1)  # unknown niche: any


def test_instruction_and_messages():
    instr = briefs.build_instruction("ig_reel", "Education", "study apps", 22)
    assert "an Instagram Reel for an Education brand" in instr and "Length: about 20 s." in instr
    assert "top 15%" in instr
    msgs = briefs.build_messages(instr, _pool()[:1])
    assert msgs[0]["role"] == "system" and "Example 1 (topic: protein, breakfast, oats)" in msgs[1]["content"]
    assert msgs[1]["content"].rstrip().endswith("when the video uses them).")
    assert "Example" not in briefs.build_messages(instr, [])[1]["content"]


def test_pick_best_prefers_a_draft_that_passes_everything():
    instr = briefs.build_instruction("ig_reel", "Education", "x", 20)
    weak = dict(GOOD, shots=[])
    res = briefs.pick_best(instr, ["not json", json.dumps(weak), "```json\n" + json.dumps(GOOD) + "\n```"])
    assert res["allChecksMet"] and res["candidatesPassing"] == 1 and res["candidates"] == 3
    assert res["brief"]["hook"] == "h"


def test_pick_best_flags_overlong_shots_and_raises_on_no_json():
    instr = briefs.build_instruction("ig_reel", "Education", "x", 10)
    long = dict(GOOD, shots=[{"time": "0-5s", "shot": "a"}, {"time": "5-60s", "shot": "b"}])
    res = briefs.pick_best(instr, [json.dumps(long)])
    assert not res["allChecksMet"] and res["checks"]["fits_length"] is False
    try:
        briefs.pick_best(instr, ["nope"])
        raise AssertionError("should have raised")
    except briefs.VideoBriefError:
        pass


def test_negative_prompt_never_bans_what_the_video_shows():
    b = dict(GOOD, prompt="A hand stirs hot chocolate; a tag reading 'Winter Magic'. Vertical 9:16.",
             people="none", on_screen_text=["Winter Magic"],
             negative_prompt="cartoon, people, faces, hands, text, subtitles, blurry, chocolate stains")
    out = briefs.clean_negative(b)["negative_prompt"]
    assert out == "cartoon, people, faces, blurry, chocolate stains"  # people kept: the brief has none
    assert briefs.clean_negative(dict(b, people="one barista"))["negative_prompt"] == "cartoon, blurry, chocolate stains"
