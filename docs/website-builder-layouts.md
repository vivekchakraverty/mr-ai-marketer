# Website builder: research-backed layouts

The Website Builder offers **24 preset layouts plus a Custom option**. Every
preset orders its sections according to published usability research. The
same rules are added to each section's generation prompt, and the **Layout
check** lints any outline (including Custom ones) against them.

Source of truth: `backend/app/services/website_layouts.py`. The table below
was generated from that file. If you change the code, update this doc.

## Evidence grades

- **strong**: eyetracking or usability studies with many participants, findings repeated over years (mostly Nielsen Norman Group, Google Research).
- **moderate**: a real study or measurement, but a single site, a narrower sample or a known counterexample.
- **practice**: widely recommended, backed by vendor case studies or expert guidance, but no controlled study we could find. These are defaults, not laws.

## The rules

| Rule | Grade | Finding | Sources |
| --- | --- | --- | --- |
| Say what it is, and offer the main action, in the first screen | **strong** | In NN/g's 2018 eyetracking study, 57% of viewing time was above the fold and 74% within the first two screenfuls. People do scroll, but the top of the page is read most. | [1](https://www.nngroup.com/articles/scrolling-and-attention/) |
| Put the key message and action on the left | **strong** | About 80% of fixations fell on the left half of the page across 120+ participants and 130,000+ fixations; widening the screen by 900px moved the attention peak only ~200px. | [1](https://www.nngroup.com/articles/horizontal-attention-leans-left/) |
| Logo top-left, linked home; navigation visible on desktop | **strong** | Users were 6x more likely to fail to reach the homepage in one click when the logo was centered. Hiding desktop navigation behind a menu icon cut discoverability sharply and made tasks slower (179 participants, 6 sites); the penalty on mobile was smaller. | [1](https://www.nngroup.com/articles/centered-logos/), [2](https://www.nngroup.com/articles/hamburger-menus/) |
| Descriptive headings so people can scan in a 'layer cake' | **strong** | Without strong cues, people scan in an F-pattern and miss content. Clear headings and subheadings produce the 'layer-cake' pattern, which NN/g calls by far the most effective way to scan. | [1](https://www.nngroup.com/articles/f-shaped-pattern-reading-web-content/), [2](https://www.nngroup.com/articles/text-scanning-patterns-eyetracking/) |
| Simple and familiar beats novel | **strong** | Visual complexity and prototypicality shaped first impressions within 17–50 ms; pages with low complexity and a familiar structure were rated most appealing (Google Research, 2012). | [1](https://research.google/pubs/pub38315/) |
| Keep image–text rows aligned, not zigzag | **moderate** | In eyetracking, alternating image and text sides made scanning less efficient: images became obstacles and the pattern was less predictable than aligned rows. | [1](https://www.nngroup.com/articles/zigzag-page-layout/) |
| No auto-rotating hero carousels | **moderate** | On nd.edu about 1% of visitors clicked the homepage slider, and 84–89% of those clicks were on the first slide. One site, so treat it as a strong hint rather than a law. | [1](https://www.orbitmedia.com/blog/rotating-sliders-hurt-website/) |
| Single-column forms, as short as possible | **moderate** | 702 participants finished a single-column form ~15 s faster than a multi-column one (CXL). Baymard saw fewer skipped fields and errors. One HubSpot test of a 13-field form favoured two columns, so very long forms are the exception. | [1](https://cxl.com/research-study/form-field-usability/), [2](https://baymard.com/blog/avoid-multi-column-forms) |
| FAQs as an accordion | **moderate** | NN/g finds accordions an intuitive way to present FAQs and useful on mobile, where long pages are abandoned; for other desktop content, plain scrolling is usually easier. | [1](https://www.nngroup.com/articles/accordions-on-desktop/), [2](https://www.nngroup.com/videos/accordions-on-mobile/) |
| Contact details in the footer | **moderate** | In NN/g usability studies, people who scroll to the bottom go there on purpose, for contact information and company details, especially when they aren't in the header. | [1](https://www.nngroup.com/articles/footers/) |
| Don't make important content look like an ad | **strong** | Banner blindness persists on desktop and mobile, and legitimate content with ad-like styling is skipped too. | [1](https://www.nngroup.com/articles/banner-blindness-old-and-new-findings/) |
| Big, reachable buttons on phones | **moderate** | 49% of people observed held their phone one-handed, and thumbs drove most touches. | [1](https://www.uxmatters.com/mt/archives/2013/02/how-do-users-really-hold-mobile-devices.php) |
| If the header sticks, keep it small | **practice** | NN/g's guidance on persistent headers: they help when they hold navigation people need, and get in the way when tall; keep them compact and legible. | [1](https://www.nngroup.com/articles/sticky-headers/) |
| Plans comparable row by row | **moderate** | Baymard found the plan/feature matrix central to how people learn what each plan includes; people scan comparison tables row by row ('lawn-mower' pattern). | [1](https://baymard.com/research-articles/saas-benchmark), [2](https://www.smashingmagazine.com/2022/07/designing-better-pricing-page/) |
| Social proof just before the ask | **practice** | Widely recommended and supported by vendor case studies (e.g. a 64.5% lift when testimonials sat by the CTA), but not by a controlled study we could find. Treat as a sensible default. | [1](https://cxl.com/blog/how-why-you-should-invest-in-getting-good-testimonials-w-examples/) |
| Comfortable line length for prose | **practice** | Mixed evidence: longer lines (up to ~95 characters) are read slightly faster, but people prefer and report better comprehension with shorter ones. Effects are small. | [1](https://en.wikipedia.org/wiki/Line_length) |

### What we deliberately left out

- **Z-pattern and the Gutenberg diagram.** They are popular in design blogs, but we found no eyetracking work that supports them for web pages. NN/g's work on F-pattern, layer-cake and left-leaning attention is what the rules use instead.
- **"Above the fold is all that matters."** The same NN/g data shows people do scroll (26% of viewing time was below the second screen), so the presets use long pages, with the key message and action at the top.
- **Exact button colours, "magic" CTA wording and similar A/B-test folklore.** These results come from single tests and don't carry over from site to site.

## What the Layout check enforces

`check_layout()` returns warnings (each tagged with the rule it comes from and that rule's grade). Warnings never block anything:

1. The navigation bar comes first (logo-left-visible-nav).
2. The hero is in the first two sections, and there is only one (first-screen).
3. The page offers an action: a pricing, contact or CTA section, or a hero with a form, waitlist, app, product, event or local-business action (first-screen).
4. The footer comes last (footer-contact).
5. Proof (testimonials, stats, logos) appears within the two sections before the first pricing or contact section, or else before the last CTA band (proof-near-action).
6. There are no more than 9 body sections (simple-familiar).

All 24 presets pass the check; `backend/app/tests/test_website_layouts.py` enforces that.

## The 24 layouts

Section styles (variants) are shown in brackets. The model writes each section to fit its style, for example a `hero (form)` puts a short lead form beside the pitch.

| # | Layout | Best for | Sections, top to bottom | Why this order |
| --- | --- | --- | --- | --- |
| 1 | **SaaS: classic** | A software product with a free trial or demo | Nav → Hero (split) → Logos → Features (grid) → Steps → Testimonials (cards) → Pricing (cards) → FAQ → CTA (band) → Footer | The familiar SaaS spine: offer and trial button in the first screen, logos for instant credibility, then how it works and proof right before the plans. |
| 2 | **SaaS: product-led** | Self-serve tools where people sign up without talking to sales | Nav → Hero (centered) → Features (aligned) → Stats → Testimonials (single) → CTA (band) → FAQ → Footer | Short centered pitch, then aligned feature rows (scan down one side) and a single strong quote before the sign-up band. |
| 3 | **B2B: enterprise demo** | High-ticket B2B sales that start with a demo request | Nav → Hero (form) → Logos → Features (aligned) → Stats → Testimonials (cards) → FAQ → Contact (form) → Footer | The demo form is in the first screen; logos and stats sit before the second form, where hesitant buyers look for proof. |
| 4 | **Comparison / alternative** | 'Us vs them' or 'best alternative to X' pages | Nav → Hero (centered) → Comparison → Testimonials (cards) → FAQ → CTA (band) → Footer | A comparison table people can scan row by row, then proof and objections before the ask. |
| 5 | **Developer / open-source project** | Libraries, APIs and developer tools | Nav → Hero (split) → Features (checklist) → Steps → Stats → FAQ → CTA (band) → Footer | Developers want the what and the quick-start: a checklist of capabilities and a numbered setup. |
| 6 | **Mobile app download** | Getting installs for an iOS/Android app | Nav → Hero (app) → Features (aligned) → Stats → Testimonials (cards) → CTA (band) → Footer | Store buttons in the first screen; on phones they're full-width and thumb-reachable. |
| 7 | **Launch waitlist** | Pre-launch products collecting sign-ups | Nav → Hero (waitlist) → Features (grid) → FAQ → CTA (email) → Footer | Deliberately short: one ask, made twice, with just enough to justify it. |
| 8 | **Single product shop** | Selling one product or a small range | Nav → Hero (product) → Features (aligned) → Gallery → Testimonials (cards) → Pricing (single) → FAQ → Footer | Price and buy button up front, then details, photos and reviews before the offer is repeated. |
| 9 | **Long-form sales page** | Courses, info products and considered purchases | Nav → Hero (split) → About → Features (checklist) → Testimonials (cards) → Pricing (single) → FAQ → CTA (band) → Footer | Problem, solution, proof, offer, objections, final call. Headings carry the story for skimmers. |
| 10 | **Online course** | Courses, cohorts and workshops | Nav → Hero (split) → Features (checklist) → Steps → Team → Testimonials (cards) → Pricing (cards) → FAQ → Footer | Outcomes first, then the curriculum as steps, the instructor, and student proof before pricing. |
| 11 | **Event / webinar** | Registrations for an event, webinar or conference | Nav → Hero (event) → Features (checklist) → Steps → Team → Testimonials (cards) → FAQ → CTA (band) → Footer | Date and register button in the first screen; agenda as steps, speakers as a team grid, past attendees' words. |
| 12 | **Newsletter / creator** | Growing an email list or community | Nav → Hero (waitlist) → About → Testimonials (cards) → CTA (email) → Footer | The sign-up field is the hero; reader quotes sit right before the second sign-up. |
| 13 | **Local service business** | Plumbers, cleaners, repair and home services | Nav → Hero (local) → Services → Stats → Testimonials (cards) → FAQ → Contact (form) → Footer | Phone number and quote button in the first screen, the area served, then reviews before the form. |
| 14 | **Restaurant / café** | Restaurants, cafés and bars | Nav → Hero (split) → Menu → About → Gallery → Testimonials (cards) → Contact (visit) → Footer | Menu near the top (it's what people came for), then hours and address where they expect them. |
| 15 | **Clinic / health practice** | Clinics, dentists, therapists and practitioners | Nav → Hero (split) → Services → Team → Testimonials (cards) → FAQ → Contact (booking) → Footer | Services and the people who provide them, patient reviews and common questions, then a short booking request. |
| 16 | **Gym / fitness studio** | Gyms, studios and personal trainers | Nav → Hero (split) → Services → Team → Testimonials (cards) → Pricing (cards) → Contact (visit) → Footer | Classes, trainers and member stories, then memberships compared plan by plan, then how to visit. |
| 17 | **Hotel / B&B** | Hotels, guest houses and holiday rentals | Nav → Hero (split) → Gallery → Features (grid) → Testimonials (cards) → Contact (booking) → Footer | Photos first, amenities as a grid, guest reviews, then a booking request. |
| 18 | **Property listing** | A single property or development | Nav → Hero (split) → Gallery → Features (checklist) → Stats → Contact (booking) → Footer | Photos and key facts, then a viewing request form. |
| 19 | **Agency** | Design, marketing and development agencies | Nav → Hero (split) → Logos → Services → Gallery → Testimonials (cards) → Team → Contact (form) → Footer | Client logos and work samples carry the pitch; proof sits right before the contact form. |
| 20 | **Consultant / coach** | Coaches, consultants and advisers who sell calls | Nav → Hero (split) → About → Services → Steps → Testimonials (single) → Contact (booking) → Footer | A person-led page: who you are, what you offer, how it works, one strong quote, book a call. |
| 21 | **Freelancer portfolio** | Designers, photographers, writers and developers | Nav → Hero (centered) → Gallery → Services → About → Testimonials (cards) → Contact (form) → Footer | Work first: a portfolio grid straight after a short introduction. |
| 22 | **Nonprofit / donation** | Charities and causes raising donations or volunteers | Nav → Hero (split) → Stats → About → Steps → Testimonials (single) → CTA (band) → Footer | Impact numbers early, how donations are used as steps, one story, then the donate band. |
| 23 | **Careers / recruiting** | Hiring pages and employer branding | Nav → Hero (split) → About → Stats → Features (grid) → Team → Testimonials (single) → FAQ → CTA (band) → Footer | Culture and numbers, benefits as a grid, the team and one employee's words, then open roles. |
| 24 | **Company overview** | A general business homepage | Nav → Hero (split) → Logos → Services → About → Stats → Testimonials (cards) → CTA (band) → Footer | A conventional business homepage: high prototypicality is itself a strength for first impressions. |

## Custom

Pick **Custom** to describe the site in your own words. The model proposes the
sections, and you can add, remove, reorder and restyle them. The Layout check
re-runs on every change (debounced), so you can see when a custom outline breaks
a rule and which study the rule comes from. Presets work the same way once
generated: they are a starting point, and every section stays editable.

## Caveats

- The carousel finding comes from one university site; the form-layout result has a HubSpot counterexample for very long forms; the line-length evidence is mixed; proof-near-CTA is industry practice only.
- Most eyetracking work is on desktop. Thumb-reach and accordion guidance cover mobile.
- These rules are about structure. Copy quality, speed and accessibility matter as much and are not covered here.
