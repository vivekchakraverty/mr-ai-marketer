"""Caption Writer's app-side logic: the trained instruction format, the rules, and best-of-n. No GPU."""
from app.captionwriter import captions


def test_instruction_matches_training_format():
    instr = captions.build_instruction("ig_reel", "Restaurants & cafes", "Video, 12 s, vertical", "winter menu",
                                       words=32, hashtags=5, emojis=0, cta="Link in bio", question=True)
    assert instr.split("\n") == [
        "Write an Instagram Reel caption for a Restaurants & cafes brand.", "Performance: top 15%.",
        "Media: Video, 12 s, vertical.", "Topic: winter menu.", "Length: about 30 words.", "Hashtags: 5.",
        "No emojis.", 'Call to action: "link in bio".', "Ask the audience a question."]
    ad = captions.build_instruction("fb_ad", "Gaming", "Image", button="Shop now", headline="50% off")
    assert "Button: Shop now." in ad and "Headline: 50% off." in ad


def test_emoji_count_handles_keycaps_flags_and_text_symbols():
    assert captions.emoji_count("Top 3️⃣ picks \U0001F1EE\U0001F1F3 \U0001F44D\U0001F3FD") == 3
    assert captions.emoji_count("arrows → and hearts ♡ are text") == 0
    assert captions.emoji_count("coffee ☕ and red heart ❤️") == 2


def test_pick_best_returns_the_first_caption_meeting_every_rule():
    instr = captions.build_instruction("ig_post", "Education", "Image", words=10, hashtags=2, emojis=1,
                                       cta="save this", question=True)
    good = "Study smarter with three simple habits today. Which one first? Save this ✨ #study #tips"
    bad = "Study smarter. #study"
    res = captions.pick_best(instr, [bad, good, good + " "])
    assert res["caption"] == good and res["allRulesMet"] and res["candidatesPassing"] == 2
    assert res["alternatives"] == [good + " "]
