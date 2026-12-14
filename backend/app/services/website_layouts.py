"""Website Builder layouts, and the UX research they are built on.

Three things live here and nowhere else, so the prompts, the layout checker and the picker
can't drift apart:

  RULES    what published research says about where things go on a page, graded by how
           strong the evidence is, each with the instruction it becomes in a section prompt.
  VARIANTS the arrangements a section kind can take (a hero with a form, a pricing table…).
  LAYOUTS  24 page layouts for common business goals, each an ordered list of sections.

Plus check_layout(), which reads any section list — a preset someone edited, or a custom
layout built from scratch — against the rules and says what it would cost.

EVIDENCE GRADES. "strong": large eyetracking or controlled studies, replicated or from a
research body with a long record (NN/g, Google Research). "moderate": one controlled study
or consistent usability-testing findings. "practice": repeated practitioner advice and vendor
case studies, not controlled research. The grade travels with every rule into the UI, so a
"practice" rule is never presented as proven. The full write-up, with what each study did and
didn't show, is docs/website-builder-layouts.md.
"""
from __future__ import annotations

# --- Research rules ------------------------------------------------------------------------
#
# `prompt` is added to the section prompt for every kind in `kinds` ("*" = all). Keep each
# one short: these are paid for in prompt tokens on every GPU call.

RULES: list[dict] = [
    {
        "id": "first-screen",
        "title": "Say what it is, and offer the main action, in the first screen",
        "finding": "In NN/g's 2018 eyetracking study, 57% of viewing time was above the fold and 74% within the "
                   "first two screenfuls. People do scroll, but the top of the page is read most.",
        "evidence": "strong",
        "sources": [{"label": "NN/g: Scrolling and Attention (2018)",
                     "url": "https://www.nngroup.com/articles/scrolling-and-attention/"}],
        "kinds": ["hero"],
        "prompt": "The headline says plainly what this is and who it is for; the primary button is visible "
                  "without scrolling. Keep the hero within one screen height.",
    },
    {
        "id": "attention-left",
        "title": "Put the key message and action on the left",
        "finding": "About 80% of fixations fell on the left half of the page across 120+ participants and "
                   "130,000+ fixations; widening the screen by 900px moved the attention peak only ~200px.",
        "evidence": "strong",
        "sources": [{"label": "NN/g: Horizontal Attention Leans Left",
                     "url": "https://www.nngroup.com/articles/horizontal-attention-leans-left/"}],
        "kinds": ["hero", "about", "contact"],
        "prompt": "Put the headline, key copy and primary button in the left column; images or forms go on "
                  "the right (stacked below on mobile).",
    },
    {
        "id": "logo-left-visible-nav",
        "title": "Logo top-left, linked home; navigation visible on desktop",
        "finding": "Users were 6x more likely to fail to reach the homepage in one click when the logo was "
                   "centered. Hiding desktop navigation behind a menu icon cut discoverability sharply and made "
                   "tasks slower (179 participants, 6 sites); the penalty on mobile was smaller.",
        "evidence": "strong",
        "sources": [{"label": "NN/g: Centered Logos Hurt Website Navigation",
                     "url": "https://www.nngroup.com/articles/centered-logos/"},
                    {"label": "NN/g: Hamburger Menus and Hidden Navigation",
                     "url": "https://www.nngroup.com/articles/hamburger-menus/"}],
        "kinds": ["navbar"],
        "prompt": "Brand name/logo at the far left, linking to #top. Navigation links visible from md: up; a "
                  "menu button only below md.",
    },
    {
        "id": "scannable-headings",
        "title": "Descriptive headings so people can scan in a 'layer cake'",
        "finding": "Without strong cues, people scan in an F-pattern and miss content. Clear headings and "
                   "subheadings produce the 'layer-cake' pattern, which NN/g calls by far the most effective "
                   "way to scan.",
        "evidence": "strong",
        "sources": [{"label": "NN/g: F-Shaped Pattern of Reading",
                     "url": "https://www.nngroup.com/articles/f-shaped-pattern-reading-web-content/"},
                    {"label": "NN/g: Text Scanning Patterns",
                     "url": "https://www.nngroup.com/articles/text-scanning-patterns-eyetracking/"}],
        "kinds": ["*"],
        "prompt": "Use a plain, descriptive heading (not a pun); front-load key words; short paragraphs.",
    },
    {
        "id": "simple-familiar",
        "title": "Simple and familiar beats novel",
        "finding": "Visual complexity and prototypicality shaped first impressions within 17–50 ms; pages with "
                   "low complexity and a familiar structure were rated most appealing (Google Research, 2012).",
        "evidence": "strong",
        "sources": [{"label": "Tuch et al. 2012, Google Research",
                     "url": "https://research.google/pubs/pub38315/"}],
        "kinds": ["*"],
        "prompt": "Generous whitespace, one accent colour, conventional patterns; no decorative clutter.",
    },
    {
        "id": "no-zigzag",
        "title": "Keep image–text rows aligned, not zigzag",
        "finding": "In eyetracking, alternating image and text sides made scanning less efficient: images became "
                   "obstacles and the pattern was less predictable than aligned rows.",
        "evidence": "moderate",
        "sources": [{"label": "NN/g: Zigzag Image–Text Layouts Make Scanning Less Efficient",
                     "url": "https://www.nngroup.com/articles/zigzag-page-layout/"}],
        "kinds": ["features", "services", "steps", "team"],
        "prompt": "If items have images, keep every image on the same side; never alternate sides row to row.",
    },
    {
        "id": "no-carousel",
        "title": "No auto-rotating hero carousels",
        "finding": "On nd.edu about 1% of visitors clicked the homepage slider, and 84–89% of those clicks were "
                   "on the first slide. One site, so treat it as a strong hint rather than a law.",
        "evidence": "moderate",
        "sources": [{"label": "Orbit Media research roundup on sliders",
                     "url": "https://www.orbitmedia.com/blog/rotating-sliders-hurt-website/"}],
        "kinds": ["hero", "testimonials", "gallery"],
        "prompt": "No sliders or carousels: show everything statically in a grid.",
    },
    {
        "id": "single-column-forms",
        "title": "Single-column forms, as short as possible",
        "finding": "702 participants finished a single-column form ~15 s faster than a multi-column one (CXL). "
                   "Baymard saw fewer skipped fields and errors. One HubSpot test of a 13-field form favoured "
                   "two columns, so very long forms are the exception.",
        "evidence": "moderate",
        "sources": [{"label": "CXL: Single vs multi-column forms",
                     "url": "https://cxl.com/research-study/form-field-usability/"},
                    {"label": "Baymard: Avoid multi-column forms",
                     "url": "https://baymard.com/blog/avoid-multi-column-forms"}],
        "kinds": ["contact", "hero", "cta"],
        "prompt": "Any form is a single column with labels above fields and the fewest fields possible.",
    },
    {
        "id": "faq-accordion",
        "title": "FAQs as an accordion",
        "finding": "NN/g finds accordions an intuitive way to present FAQs and useful on mobile, where long pages "
                   "are abandoned; for other desktop content, plain scrolling is usually easier.",
        "evidence": "moderate",
        "sources": [{"label": "NN/g: Accordions on Desktop",
                     "url": "https://www.nngroup.com/articles/accordions-on-desktop/"},
                    {"label": "NN/g: Accordions on Mobile", "url": "https://www.nngroup.com/videos/accordions-on-mobile/"}],
        "kinds": ["faq"],
        "prompt": "Use <details>/<summary>, all closed; questions phrased the way a customer would ask them.",
    },
    {
        "id": "footer-contact",
        "title": "Contact details in the footer",
        "finding": "In NN/g usability studies, people who scroll to the bottom go there on purpose, for contact "
                   "information and company details, especially when they aren't in the header.",
        "evidence": "moderate",
        "sources": [{"label": "NN/g: Footers", "url": "https://www.nngroup.com/articles/footers/"}],
        "kinds": ["footer"],
        "prompt": "Include contact details (email, phone, address placeholders), key links and social links.",
    },
    {
        "id": "not-ad-like",
        "title": "Don't make important content look like an ad",
        "finding": "Banner blindness persists on desktop and mobile, and legitimate content with ad-like "
                   "styling is skipped too.",
        "evidence": "strong",
        "sources": [{"label": "NN/g: Banner Blindness Revisited",
                     "url": "https://www.nngroup.com/articles/banner-blindness-old-and-new-findings/"}],
        "kinds": ["*"],
        "prompt": "Never style key content like an advert: no flashing badges, boxed promo banners or side rails.",
    },
    {
        "id": "thumb-reach",
        "title": "Big, reachable buttons on phones",
        "finding": "49% of people observed held their phone one-handed, and thumbs drove most touches.",
        "evidence": "moderate",
        "sources": [{"label": "Hoober: How Do Users Really Hold Mobile Devices?",
                     "url": "https://www.uxmatters.com/mt/archives/2013/02/how-do-users-really-hold-mobile-devices.php"}],
        "kinds": ["hero", "cta", "pricing", "contact"],
        "prompt": "On mobile, primary buttons are full width (w-full sm:w-auto) and at least 44px tall.",
    },
    {
        "id": "compact-sticky-header",
        "title": "If the header sticks, keep it small",
        "finding": "NN/g's guidance on persistent headers: they help when they hold navigation people need, "
                   "and get in the way when tall; keep them compact and legible.",
        "evidence": "practice",
        "sources": [{"label": "NN/g: Sticky Headers", "url": "https://www.nngroup.com/articles/sticky-headers/"}],
        "kinds": ["navbar"],
        "prompt": "If sticky, keep it about 64px tall with a solid background.",
    },
    {
        "id": "comparable-plans",
        "title": "Plans comparable row by row",
        "finding": "Baymard found the plan/feature matrix central to how people learn what each plan includes; "
                   "people scan comparison tables row by row ('lawn-mower' pattern).",
        "evidence": "moderate",
        "sources": [{"label": "Baymard: SaaS research", "url": "https://baymard.com/research-articles/saas-benchmark"},
                    {"label": "Smashing: Designing better pricing pages",
                     "url": "https://www.smashingmagazine.com/2022/07/designing-better-pricing-page/"}],
        "kinds": ["pricing", "comparison"],
        "prompt": "List the same features in the same order for every plan; mark one plan as recommended.",
    },
    {
        "id": "proof-near-action",
        "title": "Social proof just before the ask",
        "finding": "Widely recommended and supported by vendor case studies (e.g. a 64.5% lift when testimonials "
                   "sat by the CTA), but not by a controlled study we could find. Treat as a sensible default.",
        "evidence": "practice",
        "sources": [{"label": "CXL: Testimonials", "url": "https://cxl.com/blog/how-why-you-should-invest-in-getting-good-testimonials-w-examples/"}],
        "kinds": ["cta"],
        "prompt": "Next to the button, add one short line of proof (a rating or customer count placeholder).",
    },
    {
        "id": "readable-measure",
        "title": "Comfortable line length for prose",
        "finding": "Mixed evidence: longer lines (up to ~95 characters) are read slightly faster, but people "
                   "prefer and report better comprehension with shorter ones. Effects are small.",
        "evidence": "practice",
        "sources": [{"label": "Dyson & Haselgrove 2001; Shaikh & Chaparro 2005 (summary)",
                     "url": "https://en.wikipedia.org/wiki/Line_length"}],
        "kinds": ["about", "hero", "faq"],
        "prompt": "Keep running text to max-w-prose.",
    },
]

RULES_BY_ID = {r["id"]: r for r in RULES}


def guidance_for(kind: str) -> list[str]:
    """The research rules that apply to one section kind, as prompt lines."""
    return [r["prompt"] for r in RULES if "*" in r["kinds"] or kind in r["kinds"]]


# --- Section variants ----------------------------------------------------------------------
#
# Each replaces the kind's default description in the section prompt.

VARIANTS: dict[str, dict[str, str]] = {
    "hero": {
        "split": "a split hero: headline, subheadline and buttons in the left column; a product visual "
                 "(inline SVG or tinted placeholder) in the right column",
        "centered": "a short centered hero: headline, one-line subheadline and one primary button",
        "form": "a lead-capture hero: headline and 3 short benefit bullets on the left; a single-column form "
                "(name, email, one optional field, submit) in a card on the right",
        "app": "an app hero: headline and subheadline on the left with App Store and Google Play badge "
               "buttons; a phone-shaped placeholder on the right",
        "product": "a product hero: product image placeholder on the right; on the left the name, one-line "
                   "benefit, price, star-rating line and a buy button",
        "event": "an event hero: event name, date, time, location/online line and a register button on the "
                 "left; a countdown-style date card on the right",
        "waitlist": "a waitlist hero: headline, one sentence and an inline email field with a join button",
        "local": "a local-business hero: what you do and the area you serve on the left, a large tap-to-call "
                 "phone button and a 'request a quote' button; a trust line (years, rating) below",
    },
    "features": {
        "grid": "a features grid: short intro, then one card per item with an inline SVG icon, title and one sentence",
        "aligned": "feature rows: each item is a row with an image placeholder on the LEFT and title plus two "
                   "sentences on the right — the image stays on the left on every row",
        "checklist": "a two-column checklist: each item is a check icon, a bold title and one sentence",
    },
    "testimonials": {
        "cards": "testimonials: one card per quote with name, role and initials avatar",
        "single": "one large featured quote with name, role, company and a star rating",
    },
    "pricing": {
        "cards": "pricing: one card per plan with name, price, 4 bullet features and a button; highlight the "
                 "recommended plan",
        "single": "a single offer: one card with the price, what is included as a checklist, a guarantee "
                  "line and one large button",
    },
    "contact": {
        "form": "a contact section: short copy on the left; a single-column form (name, email, message, "
                "submit, no action URL) on the right",
        "booking": "a booking request: short copy on the left; a single-column form (name, email, preferred "
                   "date, preferred time, notes, submit) on the right",
        "visit": "a visit-us section: address, opening hours table and phone on the left; a tinted map "
                 "placeholder on the right",
    },
    "cta": {
        "band": "a call-to-action band: one line of copy and one large button",
        "email": "an email sign-up band: one line of copy and an inline email field with a subscribe button",
    },
}


def variant_description(kind: str, variant: str) -> str:
    return VARIANTS.get(kind, {}).get(variant, "")


# --- Layouts -------------------------------------------------------------------------------
#
# Each section is "kind" or "kind:variant". Every layout follows the same spine the research
# supports — navbar first, the offer and the action in the hero, proof before the ask, footer
# last — and differs in what sits between, by business goal.

def _s(spec: str) -> dict:
    kind, _, variant = spec.partition(":")
    return {"kind": kind, "variant": variant}


_L = [
    # id, name, category, best for, sections, why
    ("saas-classic", "SaaS: classic", "Software",
     "A software product with a free trial or demo",
     "navbar hero:split logos features:grid steps testimonials:cards pricing:cards faq cta:band footer",
     "The familiar SaaS spine: offer and trial button in the first screen, logos for instant credibility, "
     "then how it works and proof right before the plans."),
    ("saas-product-led", "SaaS: product-led", "Software",
     "Self-serve tools where people sign up without talking to sales",
     "navbar hero:centered features:aligned stats testimonials:single cta:band faq footer",
     "Short centered pitch, then aligned feature rows (scan down one side) and a single strong quote before "
     "the sign-up band."),
    ("b2b-enterprise", "B2B: enterprise demo", "Software",
     "High-ticket B2B sales that start with a demo request",
     "navbar hero:form logos features:aligned stats testimonials:cards faq contact:form footer",
     "The demo form is in the first screen; logos and stats sit before the second form, where hesitant "
     "buyers look for proof."),
    ("comparison", "Comparison / alternative", "Software",
     "'Us vs them' or 'best alternative to X' pages",
     "navbar hero:centered comparison testimonials:cards faq cta:band footer",
     "A comparison table people can scan row by row, then proof and objections before the ask."),
    ("open-source", "Developer / open-source project", "Software",
     "Libraries, APIs and developer tools",
     "navbar hero:split features:checklist steps stats faq cta:band footer",
     "Developers want the what and the quick-start: a checklist of capabilities and a numbered setup."),
    ("app-download", "Mobile app download", "Apps",
     "Getting installs for an iOS/Android app",
     "navbar hero:app features:aligned stats testimonials:cards cta:band footer",
     "Store buttons in the first screen; on phones they're full-width and thumb-reachable."),
    ("waitlist", "Launch waitlist", "Launch",
     "Pre-launch products collecting sign-ups",
     "navbar hero:waitlist features:grid faq cta:email footer",
     "Deliberately short: one ask, made twice, with just enough to justify it."),
    ("single-product", "Single product shop", "E-commerce",
     "Selling one product or a small range",
     "navbar hero:product features:aligned gallery testimonials:cards pricing:single faq footer",
     "Price and buy button up front, then details, photos and reviews before the offer is repeated."),
    ("long-sales", "Long-form sales page", "E-commerce",
     "Courses, info products and considered purchases",
     "navbar hero:split about features:checklist testimonials:cards pricing:single faq cta:band footer",
     "Problem, solution, proof, offer, objections, final call. Headings carry the story for skimmers."),
    ("online-course", "Online course", "Education",
     "Courses, cohorts and workshops",
     "navbar hero:split features:checklist steps team testimonials:cards pricing:cards faq footer",
     "Outcomes first, then the curriculum as steps, the instructor, and student proof before pricing."),
    ("webinar", "Event / webinar", "Events",
     "Registrations for an event, webinar or conference",
     "navbar hero:event features:checklist steps team testimonials:cards faq cta:band footer",
     "Date and register button in the first screen; agenda as steps, speakers as a team grid, past attendees' words."),
    ("newsletter", "Newsletter / creator", "Creators",
     "Growing an email list or community",
     "navbar hero:waitlist about testimonials:cards cta:email footer",
     "The sign-up field is the hero; reader quotes sit right before the second sign-up."),
    ("local-service", "Local service business", "Local",
     "Plumbers, cleaners, repair and home services",
     "navbar hero:local services stats testimonials:cards faq contact:form footer",
     "Phone number and quote button in the first screen, the area served, then reviews before the form."),
    ("restaurant", "Restaurant / café", "Local",
     "Restaurants, cafés and bars",
     "navbar hero:split menu about gallery testimonials:cards contact:visit footer",
     "Menu near the top (it's what people came for), then hours and address where they expect them."),
    ("clinic", "Clinic / health practice", "Local",
     "Clinics, dentists, therapists and practitioners",
     "navbar hero:split services team testimonials:cards faq contact:booking footer",
     "Services and the people who provide them, patient reviews and common questions, then a short booking request."),
    ("fitness", "Gym / fitness studio", "Local",
     "Gyms, studios and personal trainers",
     "navbar hero:split services team testimonials:cards pricing:cards contact:visit footer",
     "Classes, trainers and member stories, then memberships compared plan by plan, then how to visit."),
    ("hospitality", "Hotel / B&B", "Local",
     "Hotels, guest houses and holiday rentals",
     "navbar hero:split gallery features:grid testimonials:cards contact:booking footer",
     "Photos first, amenities as a grid, guest reviews, then a booking request."),
    ("real-estate", "Property listing", "Local",
     "A single property or development",
     "navbar hero:split gallery features:checklist stats contact:booking footer",
     "Photos and key facts, then a viewing request form."),
    ("agency", "Agency", "Services",
     "Design, marketing and development agencies",
     "navbar hero:split logos services gallery testimonials:cards team contact:form footer",
     "Client logos and work samples carry the pitch; proof sits right before the contact form."),
    ("consultant", "Consultant / coach", "Services",
     "Coaches, consultants and advisers who sell calls",
     "navbar hero:split about services steps testimonials:single contact:booking footer",
     "A person-led page: who you are, what you offer, how it works, one strong quote, book a call."),
    ("portfolio", "Freelancer portfolio", "Services",
     "Designers, photographers, writers and developers",
     "navbar hero:centered gallery services about testimonials:cards contact:form footer",
     "Work first: a portfolio grid straight after a short introduction."),
    ("nonprofit", "Nonprofit / donation", "Nonprofit",
     "Charities and causes raising donations or volunteers",
     "navbar hero:split stats about steps testimonials:single cta:band footer",
     "Impact numbers early, how donations are used as steps, one story, then the donate band."),
    ("careers", "Careers / recruiting", "Company",
     "Hiring pages and employer branding",
     "navbar hero:split about stats features:grid team testimonials:single faq cta:band footer",
     "Culture and numbers, benefits as a grid, the team and one employee's words, then open roles."),
    ("company", "Company overview", "Company",
     "A general business homepage",
     "navbar hero:split logos services about stats testimonials:cards cta:band footer",
     "A conventional business homepage: high prototypicality is itself a strength for first impressions."),
]

LAYOUTS: list[dict] = [
    {"id": i, "name": n, "category": c, "bestFor": b, "sections": [_s(x) for x in secs.split()], "why": w}
    for i, n, c, b, secs, w in _L
]
LAYOUTS_BY_ID = {l["id"]: l for l in LAYOUTS}
CUSTOM_ID = "custom"


# --- Checking a layout ---------------------------------------------------------------------

_PROOF = {"testimonials", "logos", "stats"}
_ASK = {"pricing", "cta", "contact"}


def has_action(sections: list[dict]) -> bool:
    return any(s["kind"] in _ASK for s in sections) or any(
        s["kind"] == "hero" and s.get("variant") in ("form", "waitlist", "app", "product", "event", "local")
        for s in sections)


def check_layout(sections: list[dict]) -> list[dict]:
    """What a section list would cost against the research rules. Empty means none found.

    Each warning names the rule it comes from, so the UI can show the finding and its evidence
    grade. These are warnings, never errors: a page can have good reasons to break a rule.
    """
    out: list[dict] = []
    kinds = [s["kind"] for s in sections]

    def warn(rule: str, message: str) -> None:
        out.append({"rule": rule, "message": message, "evidence": RULES_BY_ID[rule]["evidence"]})

    if not kinds:
        return [{"rule": "first-screen", "message": "The page has no sections.", "evidence": "strong"}]
    if kinds[0] != "navbar":
        warn("logo-left-visible-nav", "Start with the navigation bar, so the logo and links are where people "
                                      "look for them.")
    if "hero" not in kinds[:2]:
        warn("first-screen", "Put a hero straight after the navigation: the first screen gets most of the "
                             "attention and should say what this is.")
    if kinds.count("hero") > 1:
        warn("simple-familiar", "More than one hero competes for the first impression; keep one.")
    if not has_action(sections):
        warn("first-screen", "There's no action to take: add a call to action, a contact form or pricing, or "
                             "use a hero with a form.")
    if kinds[-1] != "footer":
        warn("footer-contact", "End with a footer: people who reach the bottom look there for contact details.")
    # The decision point that needs proof in front of it: pricing or a contact form, else the
    # last call-to-action band. An email sign-up is too small an ask to need it.
    ask = next((i for i, k in enumerate(kinds) if k in ("pricing", "contact")), None)
    if ask is None:
        bands = [i for i, s in enumerate(sections) if s["kind"] == "cta" and s.get("variant") != "email"]
        ask = bands[-1] if bands else None
    if ask is not None and not _PROOF & set(kinds[max(0, ask - 2):ask]):
        if _PROOF & set(kinds):
            warn("proof-near-action", f"Move testimonials, logos or stats to just before the {kinds[ask]} section.")
        else:
            warn("proof-near-action", "Add some proof (testimonials, client logos or numbers) before you ask "
                                      "for the sale or the contact.")
    body = [k for k in kinds if k not in ("navbar", "footer")]
    if len(body) > 9:
        warn("simple-familiar", f"{len(body)} content sections is a lot; simpler pages make a better first "
                                "impression. Consider merging or cutting.")
    return out


def skeleton(layout_id: str) -> list[dict] | None:
    """A preset's section list, or None for the custom layout (the model proposes one)."""
    layout = LAYOUTS_BY_ID.get(layout_id or "")
    return [dict(s) for s in layout["sections"]] if layout else None


def catalog() -> dict:
    """Everything the picker and the outline editor need, in one response."""
    return {
        "layouts": LAYOUTS,
        "rules": [{k: r[k] for k in ("id", "title", "finding", "evidence", "sources")} for r in RULES],
        "variants": {k: list(v) for k, v in VARIANTS.items()},
    }
