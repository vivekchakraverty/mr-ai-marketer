# Mr. AI Marketer

[![CI](https://github.com/vivekchakraverty/mr-ai-marketer/actions/workflows/ci.yml/badge.svg)](https://github.com/vivekchakraverty/mr-ai-marketer/actions/workflows/ci.yml)
[![Build desktop app](https://github.com/vivekchakraverty/mr-ai-marketer/actions/workflows/build.yml/badge.svg)](https://github.com/vivekchakraverty/mr-ai-marketer/actions/workflows/build.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platform: Windows](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6.svg)](#getting-set-up)

A desktop app that does the marketing work a small team would otherwise do by hand: research
what to say, write it, publish it, track what happened, and keep your website safe. It runs on **your own computer**,
using **your own accounts**. There is no company server in the middle, no subscription, and
nothing of yours is uploaded anywhere you didn't point it at.

It looks like a friendly beach-themed app. Underneath it is more than thirty separate
tools wired into one place.

---

## Table of contents

- [What you can actually do with it](#what-you-can-actually-do-with-it)
- [What it costs to run](#what-it-costs-to-run)
- [Getting set up](#getting-set-up)
- [The tools, one by one](#the-tools-one-by-one)
- [How it's built (in plain terms)](#how-its-built-in-plain-terms)
- [The technology, explained](#the-technology-explained)
- [Configuration reference](#configuration-reference)
- [Keeping an eye on it](#keeping-an-eye-on-it)
- [Checking it for security problems](#checking-it-for-security-problems)
- [Privacy and your data](#privacy-and-your-data)
- [Troubleshooting](#troubleshooting)
- [What this is built on, and their licences](#what-this-is-built-on-and-their-licences)

---

## What you can actually do with it

Twelve screens, grouped by what you're trying to get done:

| Screen | What it's for |
| --- | --- |
| **Home** | The front door: recent work and shortcuts. |
| **Research / Strategy** | Decide what to do: marketing plan, brand, topics, sales leads, influencers, buyer personas, a four-week content calendar. |
| **Create** | Make it: blog posts, guest posts, tutorials, documentation, websites, emails, video briefs, and posts for Bluesky, Mastodon, Tumblr, Facebook and Instagram. |
| **Engage** | Your own Bluesky, Mastodon and Tumblr feeds: reply, post, keep up with your community. |
| **Analytics** | What happened: your sales pipeline, email opens and clicks, and how your Bluesky and Mastodon posts did. |
| **Manage** | Live trackers for ad campaigns, budgets, leads and influencer outreach. |
| **Community** | Run a Telegram community: an open group anyone can be added to, and a paid channel people subscribe to. |
| **Align** | Find the audience for something you made: writing, music, videos, games or visual art. |
| **Distribute** | Connect the places you publish to, including your own websites, and send finished work out now or on a schedule. |
| **Security** | Check your own websites for security problems, with the fix for each one. |
| **Library** | Everything the app has ever made for you, in one list. |
| **Settings** | Your accounts and keys, all stored encrypted on your machine, plus backups and updates. |

### Everything at a glance

| Area | Tools |
| --- | --- |
| Research | [Marketing Plan](#research--strategy) with Keyword Surfer, Brand Studio, Topic Scout, Lead Gen Agent, Influencer Database, Buyer Persona, Content Calendar |
| Create | [Blog Writer](#create), Guest Post Suggester, Tutorial Maker, DocuMaker, Bluesky / Mastodon / Tumblr Post Creators, Email Writer, Video Brief, FB + IG Caption Writer, FB + IG Topic Ideas, Website Builder |
| Inside the post creators | Hashtag Suggester, posting-time guidance, companion images |
| Publish | [Channels](#distribute), Distribution Calendar, cloud posting, Blog sites (HTML and WordPress), Website editor |
| Measure | [Outreach CRM, Email, Bluesky and Mastodon analytics](#analytics) |
| Find your audience | [Align](#align) for Writing, Music, Videos, Games and Visual Art |
| Protect | [Website security](#security): quick scan, malware checks, deep scans, Cloudflare protection, 24/7 monitoring |
| Across the app | [Workspaces, Notification Center, scrap shelf, backups, updates](#across-the-whole-app) |

---

## What it costs to run

The app itself is free. The AI models it uses are not free to run, but they're cheap, and two
accounts cover essentially everything.

### Hugging Face — budget around **$10/month**

[Hugging Face](https://huggingface.co) is where the AI models live. Think of it as an app
store for AI, except you rent the computer that runs them by the second.

Sign up, then add around **$10 of monthly credits**. In practice that covers a lot: most
generation in this app is short bursts of text, and the amount you'd spend writing a few
blog posts, a stack of social posts and a marketing plan lands well inside that. You can set
a hard spending cap so it can never surprise you.

You'll need a **token** (Hugging Face's word for a password that apps use on your behalf).
Create one at Settings → Access Tokens, then paste it into this app's Settings screen. Give
it read access; if you plan to deploy your own Spaces, give it write access too.

### Modal — **free, and they give you about $30 of GPU credit**

[Modal](https://modal.com) rents graphics cards by the second. Graphics cards are what make
image generation and the larger text models fast.

Signing up is free and new accounts get roughly **$30 of free GPU credit** — for this app's
usage that goes a long way, and for many people it never runs out. You need Modal for:

- **Video Brief** and the **FB + IG Caption Writer**, which run their own models on your GPU
- **Align → Games**, which looks at frames of your gameplay
- **Brand Studio** visuals, and its text model at full speed
- the **Email Writer**, optionally: it's free without Modal, just slower

Skip Modal and everything else still works.

Modal bills per second of GPU time, so set a budget cap under **Usage & Billing → Budgets**
before you start. That takes ten seconds and removes the only real risk.

### Everything else is free

Bluesky, Mastodon, Reddit, Discord, Telegram, LinkedIn, Facebook and the rest are free
accounts. The search tools use free public sources. The database is a file on your disk. The
Security screen needs no account for its basic scan; its optional malware checks, Cloudflare and
Oracle features use your own free accounts.

---

## Getting set up

### Just want to use it

Download the latest `mr-ai-marketer-Setup-<version>-x64.exe` from
[Releases](../../releases) and run it. Windows 10/11, 64-bit. Nothing else to install —
Python and the whole engine are inside the installer, which is why it's around 600MB.
For version 3.0.0, open the [v3.0.0 release](../../releases/tag/v3.0.0) and choose the
Windows installer there. The macOS and Linux downloads on the same page are experimental.

**Windows will warn you before it runs.** You'll get a blue *"Windows protected your PC"*
box from SmartScreen. That's expected and it isn't a virus warning: it means the installer
isn't signed with a code-signing certificate, which costs a few hundred dollars a year and
this project doesn't have one. Click **More info** → **Run anyway**. If you'd rather not
take that on trust, build it yourself from source below — the result is the same app.

It installs for your user only, so it won't ask for administrator rights, and you can put
it wherever you like.

Your data — the database and everything the app generates — lives in
`%APPDATA%\mr-ai-marketer`, separate from the program itself. **Uninstalling deliberately
leaves it alone**, so reinstalling or upgrading picks up exactly where you left off. If you
want it gone, delete that folder by hand.

#### Updates

The app checks for new versions when it starts, and every six hours while it's open. When
there's one, a bar appears across the top saying so.

**Nothing downloads until you say so.** The update is roughly the size of the installer, and
spending that much of your connection without asking would be rude — so you get a *Download
update* button, then a progress bar, then a *Restart and install* button. If you'd rather not
restart right then, click nothing: it installs the next time you close the app.

Updates after the first are usually much smaller than a full re-download. The app works out
which parts actually changed and fetches only those.

Your settings, accounts and everything in your Library survive an update untouched — the
update replaces the program, not your data folder. You can check for updates by hand any time
in **Settings → App updates**, which is also where the current version is shown.

On macOS this doesn't work yet and the app will tell you so: Apple requires updates to be
signed, and this project doesn't have a certificate. Mac users download new versions manually.

### Building it yourself

#### What you need first

- **Windows 10/11** (the main supported system; macOS and Linux builds are experimental).
- **Node.js 22+** — [nodejs.org](https://nodejs.org).
- **Python 3.11 or 3.12** — [python.org](https://python.org).
- **WSL2 with Docker** — only needed for publishing and lead generation. The app walks you
  through installing it the first time you open Distribute.

#### Install

```bash
git clone <your fork of this repo>
cd "mr ai marketer"
```

Backend:

```bash
cd backend && python -m venv .venv && .venv\Scripts\pip install -r requirements.lock.txt
```

`requirements.lock.txt` is the exact set of versions this app is tested with.
`requirements.txt` is the shorter, commented list of what it directly needs — install from
that one instead if you're deliberately upgrading something.

App:

```bash
cd electron && npm install && npm run dev
```

#### Building the installer

Three steps, in order. The backend has to be frozen before Electron can bundle it, because
electron-builder copies `backend/dist/` in as a resource.

First, fetch `ffmpeg.exe` and `ffprobe.exe` into `resources/ffmpeg/win/` — they aren't in the
repo. [resources/ffmpeg/README.md](resources/ffmpeg/README.md) says where to get them. Use the
**essentials** build, not full: this app only extracts audio and grabs frames, and full adds
about 300MB to what every user downloads for codecs nothing here calls.

Then freeze the backend (slow — around 45 minutes, and it produces roughly 1.3GB):

```bash
cd backend && .venv\Scripts\python -m PyInstaller backend.spec --noconfirm
```

Then build the installer:

```bash
cd electron && npm run build:win
```

The result is `electron/release/mr-ai-marketer-Setup-<version>-x64.exe`, around 600MB. It's
unsigned unless you supply a certificate, so it will trip SmartScreen exactly as described
above.

Tagging a commit `v*` runs all of this on GitHub Actions for Windows, macOS and Linux and
opens a draft release — see [.github/workflows/build.yml](.github/workflows/build.yml).

### First run

A short setup walkthrough runs the first time you open the app; you can repeat it from
**Settings → Setup walkthrough**. The one thing worth doing straight away is pasting in your
Hugging Face token. That alone unlocks most of the app.
Everything else — Bluesky, Mastodon, your mail account, Modal — is optional and can be added
whenever you need the tool that uses it.

Two tools, Blog Writer and Brand Studio, need **fine-tuned models you deploy yourself** as
Hugging Face Spaces. A Space is a small hosted app; the free CPU tier is enough, it just takes a
minute to wake up. See [Configuration reference](#configuration-reference) for which variable
points at which Space. Until you deploy them, those tools say so plainly instead of failing in a
confusing way. The Email Writer works out of the box on the project's public Space, and you can
point it at your own.

Video Brief, the FB + IG Caption Writer and Align → Games set up their own model in your Modal
account. Video Brief and the Caption Writer have a setup button in Settings; Games does it on
your first analysis.

---

## The tools, one by one

### Research / Strategy

**Marketing Plan Generator.** Describe your business, budget and team. Get back a ten-section
strategy — SEO, social, paid ads, a budget split and a 90-day timeline. It looks up real
keyword data and real advertising benchmarks rather than inventing numbers, and it reads from
a library of marketing books to ground its advice. A second tab,
[Keyword Surfer](#keyword-surfer), collects search volumes from real Google results pages and can
feed them into a plan.

**Brand Studio.** A twelve-section brand document: who you are, how you sound, what you
promise, what you never say, plus visual direction. Written by a model fine-tuned on branding
literature. Can also generate brand imagery if you connect Modal.

**Topic Scout.** Finds stories gaining momentum in your niche before they're obvious. Pulls
from news, forums, code repositories, research papers, search trends, video and social, then
groups them into topics, measures each against the previous period, and reads the mood around
them. Every topic comes with its sources so you can check the claim.

**Lead Gen Agent.** Describe what you sell and who buys it. An agent finds matching
businesses, learns your taste as you approve and reject them, finds and verifies email
addresses, and drafts personalised outreach for you to approve. Nothing sends without you.

**Influencer Database.** A bundled catalogue of Instagram creators. Filter by niche, follower
count and post count, narrow to verified or contactable, export a shortlist as a spreadsheet.

**Buyer Persona.** Generate evidence-based buyer profiles from saved Align analysis,
project details, and bounded market research. Completed reports are saved locally.
See [the guide](docs/buyer-personas-2.md).

**Content Calendar.** Use a completed Buyer Persona report to build a four-week channel
rhythm and topic plan. Bluesky and Mastodon plans include measured posting-time guidance;
Mastodon timing is specific to your server.

### Create

**Blog Writer.** SEO-shaped articles from a topic and a keyword, exported as a Word document.
After writing, it adds links:

- **Outbound:** 2–4 per 1,000 words. They go only to sites on the
  [Tranco](https://tranco-list.eu) top-1M list that showed up in a web search for the topic
  and its section headings. Social media and Q&A sites are skipped, and every page is
  checked to make sure it loads.
- **Internal:** 2–3 to your own pages, if you enter your website. They're taken from its
  sitemap, its WordPress API or its RSS feed.

Relevance is scored with the small `BAAI/bge-small-en-v1.5` embedding model, run locally.
Links are only placed where the score clears a threshold, so a thin topic can get fewer
links. The links appear in both the article and the .docx.

**Pictures (optional).** Choose one of 12 styles and 1–5 pictures: Photo, Cinematic, Flat
vector, Editorial, Isometric, 3D render, Watercolour, Line art, Minimal, Retro poster, Paper cut or
Anime. A small writing model plans one picture for the opening and for evenly spread
sections. The pictures are drawn with free Hugging Face models (FLUX.1-schnell first, then
FLUX.1-dev and SDXL), on **your own** Hugging Face token from Settings, so they use your free
monthly inference credits. The token needs the "Make calls to Inference Providers"
permission. Each picture gets:

- a caption under it;
- alt text of at most 125 characters that names the primary keyword. If the model's
  description leaves the keyword out, it is added at the front.

The pictures go into the article and the .docx, and are saved next to the .docx, where Blog
Publisher picks them up. Each picture can have its caption, alt text, prompt or style edited
and be redrawn; the saved article and the .docx are updated to match.

The Tranco list is served from a Cloudflare Worker (`cloudflare/tranco-mirror/`) that keeps
a daily copy in R2. The app downloads it about once a week into a local index, so lookups
never depend on tranco-list.eu being up.

**Website Builder.** Makes a website you can host anywhere, from either of two starting points.

*From a design* turns a design into website code. It accepts:

- an HTML mockup: an `.html` file, a `.zip` with its CSS, images and fonts, or a public link
- a Claude Design mockup: its HTML or `.zip` export, or a public share link
- a Figma link: a frame or a file, read through the Figma API with a personal access
  token you add in Settings

Mockups are rendered in headless Chromium first, so the model sees what the design looks
like, not just its markup. Figma frames come with a layer spec (auto-layout, spacing,
colors, type), their images and their icons as SVG. A Hugging Face vision model (Qwen3-VL,
then Qwen2.5-VL, then Gemma 3) writes semantic, responsive, accessible HTML + CSS or
Tailwind. If no vision model is available, coding models are used. You get a live
preview at desktop, tablet and mobile widths, the design side by side, the code, a
downloadable `.zip`, and a box to ask for changes.

*From a layout* (prototype) writes a landing page from a description of your business. Pick one of
**24 layouts** based on usability research, such as SaaS, local business, restaurant, portfolio,
course or nonprofit, or choose **Custom**. You get an outline to edit, and a layout check points out
anything that goes against the research
([the layouts and the studies behind them](docs/website-builder-layouts.md)). The page is then
written section by section and opened in a drag-and-drop editor, where you can also select a section
and say what to change. Saving gives you a standalone `index.html`.

This one needs a **Hugging Face PRO account**, because it runs on a ZeroGPU Space in your own
account. *Set it up for me* creates that Space, which is public, and the GPU time comes out of your
own quota. Your token needs write access for the setup.

**Guest Post Suggester.** Finds sites that publish outside contributors, ranked by authority,
and pulls out their submission details.

**Tutorial Maker.** Give it a topic; it finds the best tutorial video, reads the comments to
judge whether viewers actually rate it, transcribes it, and writes a step-by-step guide with
real screenshots pulled from the video at the right moments.

**DocuMaker.** Upload a screen recording. It transcribes what you did, writes the
documentation, and matches screenshots to each step.

**Bluesky Post Creator.** Learns from posts that genuinely performed well in your corner of
the internet, then writes in that shape — without copying anyone. Gets better the longer you
use it. Adding a niche collects its posts for you.

**Mastodon Post Creator.** The same idea for Mastodon, with one addition: Mastodon has no
central rulebook, and servers differ sharply on automation and promotion. The tool reads your
server's actual rules and makes you read them before it will write anything.

**Tumblr Post Creator.** Learns from Tumblr posts that earned more notes than their own blog
usually gets, tags included. Nothing is imported until you press *Import*.

All three creators share the same helpers:

- **Hashtag Suggester.** Ranks tags on fit to your draft, what's trending, and real usage
  numbers. When it can't get real data it says so rather than guessing.
- **Posting time.** Shows which hours did better, measured on real posts, along with how big the
  difference is. Mastodon timing is measured on your own server.
- **Companion images.** The app suggests an image prompt, you edit it, and nothing is drawn until
  you press Generate.

**Email Writer.** Marketing emails from a one-line brief, written by a model fine-tuned on
real campaigns. It also predicts a click-through rate so you can compare drafts — a
statistical estimate, always labelled as one.

**FB + IG Topic Ideas.** Pick a niche and see which kinds of post and which topics did better or
worse than usual for real Facebook and Instagram accounts, and how strong the evidence is. One
click takes a topic to Video Brief or the Caption Writer.

**Video Brief.** Describe a topic and get a ready-to-film plan for a Reel, post or ad: a
text-to-video prompt, a hook for the first two seconds, a shot list, on-screen text and style
notes, modelled on real top-performing videos in your niche.

**FB + IG Caption Writer.** A model trained on captions that out-performed their own accounts.
Set the length and the number of hashtags and emojis, and optionally a call to action or a
question. It writes eight drafts and keeps the first that follows every rule.

### Engage

**Engage** puts your Bluesky timeline, notifications and suggested people to follow, your Mastodon
community, and your Tumblr dashboard and activity inside the app, so you can reply without leaving.
Each tab speaks its own network's language rather than a lowest common denominator: the Tumblr side
reblogs (with or without a comment) instead of replying, because that is what Tumblr's API
can do and how conversation there actually works, and it treats tags as a real field because
on Tumblr they are the distribution.

Posts can carry pictures with alt text, video, or a YouTube embed, and Bluesky and Mastodon posts
can carry a sound file. Links in a Bluesky post become preview cards.

### Analytics

Four views:

- **Outreach CRM**: your sales pipeline from the Lead Gen Agent, as a board.
- **Email**: opens, clicks and bounces for everything the app has sent.
- **Bluesky**: your posts compared with a cohort of similar accounts.
- **Mastodon**: how the posts on your account have done, read live from your server.

### Manage

Two trackers that recalculate as you type:

- **Social Media Ads Tracker**: daily performance, campaigns, creatives, leads and sales, budget
  against targets, and a dashboard that adds it all up.
- **Influencer Outreach Tracker**: everyone you've contacted and where each conversation stands.

### Community

**Community** runs a Telegram community from inside the app. It is two chats, because
Telegram shows every message in a chat to everyone in it and gives you no way to hide one post
from some members: an **open group** your admins add people to, and a **paid channel** people
subscribe to. Telegram itself takes the subscription payment (in Telegram Stars), renews it
monthly, and removes anyone who stops paying — no card details ever touch this app.

Both chats are embedded in the app as the real Telegram client, so you read and reply without
leaving. There are two ways in:

* a **bot** you make with Telegram's @BotFather, which runs the paid side, and
* your **own Telegram account**, signed in on the Account tab, which is what lets you *create*
  groups and add members — a bot can do neither, by Telegram's design.

The account login needs an `api_id`/`api_hash` you get free from
[my.telegram.org/apps](https://my.telegram.org/apps); the app ships without one on purpose, so
every install uses its own. Your login is stored encrypted on your machine and shows up in
Telegram under Settings → Devices, where you can revoke it any time.

One honest limit: Telegram lets people refuse being added to groups by anyone who isn't a
contact, and slows down accounts that add lots of strangers. The app reports each person's
result individually and offers an invite link for the ones it can't add, rather than pretending
it worked.

### Align

Give it something you made and it helps you find the people who would like it.

- **Writing.** Upload a manuscript (TXT, Markdown, DOCX, PDF or EPUB). It drafts a profile of the
  work for you to correct, then suggests the channels and communities where its readers are.
- **Music.** Measures a song on your own computer with the bundled Essentia engine, then ranks
  platforms and feedback communities for your style, release stage and goal. It never treats tempo
  or key as proof of genre or demand. If you name one to three comparable artists, it looks up their
  audiences in MusicBrainz and ListenBrainz; only the names are sent.
- **Videos.** Compares your reel with public YouTube videos to look for copies. See
  [coverage limits and scoring](docs/align-videos.md).
- **Games.** Looks at a gameplay video and reports who might play it, which platforms fit, and
  comparable games if you add a free IGDB key. See [the guide](docs/align-games.md).
- **Visual Art.** Suggests labels for an image, which you can edit, then shows where that look is
  discovered on Artsy and how people rated similar work in a public study. See
  [the guide](docs/align-visual-art.md).

Finished analyses can be used as evidence in **Buyer Persona**.

### Distribute

**Distribute** connects your publishing channels and pushes finished work out. Ten are built
in (Bluesky, Mastodon, X, LinkedIn, Facebook, Instagram, Discord, Reddit, email, and Discord
replies) and you can **add hundreds more yourself** — the engine ships with connectors for
around 750 services, and the app can browse that catalogue and wire a new one up for you
without writing any code.

Send something now or schedule it. The send history shows the exact text, picture and any error for
each post, and a failed send can be retried.

**Cloud posting** is optional. Scheduled Bluesky and Mastodon posts can go out from a small Space in
your own Hugging Face account, so they're published even when your computer is off. Set it up in
**Settings → Cloud posting**.

The **Distribution Calendar** shows scheduled posts alongside country and regional
observances. Dates are displayed in your local time zone; see the
[calendar guide](docs/distribution-calendar.md).

**Distribute → Blog sites** publishes articles to your own websites, now or on a schedule:

* **WordPress**, through a small plugin that comes with the app. Save the zip from *Connect a
  site*, upload it in WordPress, create a connection key under Settings → Mr. AI Marketer, and
  paste that key into the app. WordPress holds scheduled posts, so they go out with the app closed.
* **Plain HTML sites**, over SFTP, FTPS, FTP, or a GitHub repository that your host deploys from.
  Scheduled posts need the app open; one that was missed goes out the next time you open it.

Nothing is published to a site until it is verified as yours. For an HTML site the app uploads a
small file and reads it back from the public address; for WordPress the plugin and the app each
prove they hold the same key. Publishing never overwrites a page it did not create.

**Distribute → Website editor** looks after what is already on a connected plain HTML site:

* **Posts**: write, edit, preview in your site's own design, and delete. A new post or a change to a
  live one can go out now or on the same schedule as Blog sites, and the blog's front page keeps up.
* **Pages and pictures**: change a page's text, title, description and pictures without touching its
  design, or edit its HTML. Start new pages from a copy of an existing one. Page edits are saved to
  the site at once; only posts can be scheduled.
* **Undo**: every file is copied to this computer before it is replaced or deleted, so a change can be
  put back. The last 20 copies of each file are kept, and they are not part of a database backup.

Reddit posts and Discord replies always pause for your approval before they go out. That's
deliberate: it's the line between automation that builds an audience and automation that
reads as spam.

### Security

Checks websites you own for security problems and tells you how to fix each one. It is
[SiteWarden](https://github.com/vivekchakraverty/sitewarden) built into the app: there's nothing
else to install. **You have to prove a site is yours** before it can be scanned, with a DNS record
or a meta tag. Websites you connected in Distribute are offered as suggestions.

- **Quick scan** (seconds): HTTPS and certificate, security headers, cookies, outdated JavaScript
  libraries, mixed content, exposed files such as `.git` and `.env`, and the DNS records that stop
  others sending email in your name. You get a grade and a list of findings.
- **Fixes**: each finding explains the risk and gives the exact settings for Nginx, Apache,
  Cloudflare, WordPress and more. A report can be saved as HTML.
- **Malware and blacklists**: Google Safe Browsing, VirusTotal and URLhaus, with your own free keys.
- **Deep scan** (minutes): [Nuclei](https://github.com/projectdiscovery/nuclei) and an
  [OWASP ZAP](https://www.zaproxy.org/) baseline, run on your computer. Nothing is downloaded until
  you ask. The app installs Nuclei for you (about 140 MB with its templates). You install ZAP
  yourself and the app finds it.
- **Cloudflare protection**: connect your own free Cloudflare account to switch on HTTPS-only,
  bot protection, security headers and login rate limiting. Each change can be undone.
- **24/7 monitoring**: puts a small Worker in your Cloudflare account that watches uptime,
  blacklists and new third-party scripts, and alerts you on Slack or Discord.
- **Scheduled deep scans**: an optional agent on a free Oracle Cloud machine.

The Cloudflare and Oracle features have been tested against simulated services, not yet against
real accounts, so check each change in your own dashboard. Only scan sites you own or have
written permission to test. A clean report doesn't guarantee a site is safe: this looks from the
outside and doesn't replace a professional test.

Coming from the standalone SiteWarden app? Export a `.swsettings` file there and import it under
**Security → Backup & restore**. The same file works in both directions.

### Across the whole app

- **Workspaces.** Keep separate brands or clients apart. Each workspace has its own accounts,
  Library, calendar, drafts and data. Switch from the *Connected accounts* menu.
- **Library.** Everything you've generated, ready to reopen, edit and send on.
- **Notification Center.** Failed generations and finished reports in one place.
- **Scrap shelf.** A drawer on the right edge for text and pictures you're moving between tools.
- **Send to.** Finished work goes from a creator to Engage or Distribute in one click.
- **Backups.** Settings → Backups makes and restores copies of the app's databases, security scan
  history included. Keep the copies private: they hold your data, and the Telegram bot token if you
  use Community. Other saved keys aren't in them, so you'd re-enter those on a new computer.
- **Updates.** The app tells you about new versions and downloads only when you say so.

---

## Where the data lives

No dataset or model file ships inside the app. The site catalogues, the influencer database
and the click-through-rate model all live in Hugging Face repos and are downloaded once, on
first use, into your own data folder. Three reasons: the installer stays small, a corrected
catalogue is a push rather than a release, and a restricted dataset stays restrictable —
a file baked into a downloaded app is a file that can never be taken back.

The one thing that is never distributed at all is the CTR model's **training data**. You get
the finished model; the campaign data it was fitted on stays in a private repo that only the
retraining script reads. A model can be shared without the corpus behind it.

The marketing-plan corpus works the same way, one step further. Rather than sending you
passages to paste into a prompt, the hosted version takes the prompt, adds the passages on
its side, runs the model there and sends back only the written result. Your Hugging Face
token goes with the request so the generation is billed to you, not to whoever hosts it —
which is worth knowing before you point the app at a service you don't run. Use a
fine-grained, inference-only token if you do. The default is still to keep everything on
your own machine.

---

## Checking it for security problems

This is about the app's own code. To check your website, use the [Security](#security) screen.

```bash
python scripts/security/scan.py
```

That runs gitleaks, Trivy and Semgrep over the repo and prints one summary. It exists because
each of those tools reports a clean pass on this project when you invoke it the obvious way,
and each is wrong when it does — gitleaks skips merge commits, Trivy can't read an unpinned
requirements file and won't look inside a virtualenv, and Semgrep ignores anything under a
directory called `vendor`. The script's own docstring explains each trap. Install the tools
first; it tells you how for whichever one is missing.

---

## How it's built (in plain terms)

Three pieces that talk to each other on your own machine:

```
┌─────────────────────────────┐
│  The window you see         │   Electron + React
│  (buttons, forms, results)  │
└──────────────┬──────────────┘
               │  local messages, never leaves your PC
┌──────────────▼──────────────┐
│  The engine                 │   Python + FastAPI
│  (does the actual work)     │
└──────────────┬──────────────┘
               │
      ┌────────┼─────────┬──────────────┐
      ▼        ▼         ▼              ▼
   Your      AI models  Publishing   The internet
   files     you rent   engine       (public data)
   (SQLite)  (HF/Modal) (Docker)
```

- **The window** is a normal desktop app.
- **The engine** is a small web server that only listens to your own computer.
- **Your data** is a single database file plus generated documents, in your user folder.
- **AI models** are rented per use from Hugging Face, or run on a GPU via Modal.
- **The publishing engine** runs in a container on your machine and holds the connections to
  your social accounts.
- **Website security and music analysis** run inside the desktop app itself, with no extra service
  to start.

---

## The technology, explained

Plain-language notes on each piece and why it's there.

### The app itself

| Thing | What it is |
| --- | --- |
| **Electron** | Lets a web-style interface run as a proper desktop app. |
| **React + TypeScript** | Builds the interface. TypeScript catches mistakes before you see them. |
| **Vite** | Rebuilds the app instantly while developing. |
| **Zustand** | Remembers what you typed as you move between screens. |

### The engine

| Thing | What it is |
| --- | --- |
| **Python + FastAPI** | The web server doing the work. Fast to write, easy to read. |
| **SQLite** | Your database — one file, no server, nothing to administer. |
| **PyInstaller** | Packs the engine into a single executable so users don't install Python. |

### The AI

| Thing | What it is |
| --- | --- |
| **Hugging Face Inference** | Rent a model by the request. Used for most writing. |
| **Hugging Face Spaces** | Small hosted apps. The fine-tuned models for blogs, emails and branding live here. |
| **Modal** | Rent a GPU by the second, for image generation and faster text. |
| **LoRA fine-tuning** | Cheap specialisation: instead of retraining a giant model, you train a small adapter on your examples. |
| **Sentence Transformers** | Turns text into numbers so the app can find genuinely similar things. |
| **ChromaDB** | Stores those numbers so search over your reference material is fast. |
| **faster-whisper** | Turns speech into text, on your machine, for video tools. |
| **FLUX.2 klein** | The image model behind brand visuals. |

### Website security and audience analysis

| Thing | What it is |
| --- | --- |
| **SiteWarden** | The security checks behind the Security screen, built into the app. |
| **Nuclei** and **OWASP ZAP** | Optional deep scanners that run on your computer. |
| **Cloudflare Workers** | Small programs on Cloudflare's network, used for 24/7 site monitoring in your account. |
| **Essentia.js** | Measures music on your computer, with nothing uploaded. |

### Publishing and outreach

| Thing | What it is |
| --- | --- |
| **Activepieces** | The publishing engine. Holds your social connections and does the posting. Runs in a container on your PC. |
| **Docker + WSL2** | Lets those Linux containers run on Windows. |
| **SearXNG** | A private search engine used to find leads, so searches aren't tied to you. |
| **Reacher** | Checks an email address is real before you write to it. |
| **SMTP / IMAP** | Standard mail protocols — the app sends through *your* mailbox, not a service. |

### Reading the internet

| Thing | What it is |
| --- | --- |
| **yt-dlp** | Finds and fetches video. Runs from your own connection. |
| **Piped** | A privacy-preserving front door to video search, used as a backup. |
| **ffmpeg** | The universal video/audio tool — used to grab clean screenshots and prepare audio. |
| **Overpass / OpenStreetMap** | Free map data, used to find local businesses. |
| **Playwright + Chromium** | A browser the app can drive, used to see mockups and collect keyword data. |
| **Google Trends, Hacker News, Wikipedia, RSS** | Free public signals for topic research. |

---

## Configuration reference

Everything below is optional. Apart from two defaults marked in the table, which make the Email
Writer and blog links work out of the box, **nothing points at anyone else's account** — you deploy
your own and point these at them.

Set these in your environment, or in a `.env` file in `backend/`:

| Variable | Needed for | What it is |
| --- | --- | --- |
| `HF_TOKEN` | Almost everything | Your Hugging Face token. Can also be set in the Settings screen. |
| `BLOG_WRITER_SPACE` | Blog Writer | The Space you deployed, e.g. `you/blog-writer`. |
| `TRANCO_MIRROR_URL` | Blog Writer links | Your deployment of `cloudflare/tranco-mirror`. Defaults to the repo owner's; if it can't be reached, the app falls back to tranco-list.eu. |
| `BRAVE_SEARCH_API_KEY` | Blog Writer links (optional) | Uses Brave Search to find outbound-link candidates instead of DuckDuckGo's HTML page. |
| `WEBSITE_BUILDER_SPACE` | Website Builder, *From a layout* | Your ZeroGPU Space built from `resources/website-builder-space`, e.g. `you/website-builder`. The setup button fills this in for you. |
| `EMAIL_WRITER_SPACE` | Email Writer | Your email-model Space. Defaults to the repo owner's public one. |
| `BRANDFORGE_SPACE` | Brand Studio | Your brand-model Space. Also settable in Settings. |
| `MARKETING_PLAN_SPACE` | Marketing Plan | A Space that generates the whole plan — see [Generating plans on a Space](#generating-plans-on-a-space). Without it, plans are built on this machine as before. Also settable in Settings. |
| `MARKETING_PLAN_RAG_DATASET` | Marketing Plan | A private Hugging Face Dataset holding the reference index — see [The reference index](#the-reference-index). Only used when plans are built locally. Without it, plans are still written, just without retrieval. |
| `MAIL_TRACKER_URL` | Email open/click tracking | Your tracking Space. Without it, tracking is simply off. |
| `BRANDFORGE_MODEL` | Brand Studio on Modal | Your merged model repo. |
| `BRANDFORGE_IMAGE_BUCKET` | Brand visuals | Your Hugging Face Bucket holding the image model. |

Everything else — Bluesky, Mastodon, Tumblr, mail, Modal tokens, YouTube, Figma, IGDB, Google Ads
— is entered in the **Settings** screen and stored encrypted on your machine. Keys for website
security are entered on the **Security** screen, under *API keys*, and encrypted the same way.

Tumblr is the one that takes four values rather than one, because its API is OAuth 1.0a:
register an application at [tumblr.com/oauth/apps](https://www.tumblr.com/oauth/apps) for the
consumer key and secret, then open [api.tumblr.com/console](https://api.tumblr.com/console),
pick that application, and copy the token and token secret it hands you. All four are secrets.
The blog name is optional — leave it blank and the app acts as your primary blog.

### Generating plans on a Space

By default the Marketing Plan tool does everything on your machine: keyword research, the
SEO, social and paid-ads plans, the composed strategy, and the retrieval that grounds it —
which is why it needs [the reference index](#the-reference-index) below.

Set `MARKETING_PLAN_SPACE` and all of that moves to a Space instead. Nothing to download,
no index to warm up, and the Space does its own grounding. The tool works either way; the
local path is untouched and still runs when no Space is configured.

Three things worth knowing before you point it somewhere:

- **You are still billed for the models.** Your Hugging Face token travels with the request
  and the inference runs on your account, exactly as it did locally. What is new is that the
  token leaves your machine to get there — a fine-grained, inference-scoped token is worth
  using unless the Space is your own.
- **Your Google Ads credentials travel too**, if you set them in Settings, so the official
  keyword tier runs against *your* account. Leave them empty and the Space falls back through
  its own free tiers -- Google Autocomplete and Trends, then clearly labelled LLM estimates --
  which give relative interest rather than real volumes. The plan always states which one it
  used, and Google Ads credentials are the only route to measured search volume and CPC.
  The API is free; the fiddly part is the refresh token, so there is a script for it:
  `python scripts/google_ads/auth.py --client-id ... --client-secret ...` runs the consent
  flow and prints one. Add `--developer-token` and it also verifies the credentials against
  the live API and lists your usable customer IDs. See
  [scripts/google_ads/README.md](scripts/google_ads/README.md).
- **What comes back is a plan, not a corpus.** The Space assembles its grounding internally
  and returns only the finished text.

### Keyword Surfer

**Keyword Surfer** publishes its volumes only inside a browser on a real Google results page,
so reading them means driving one. Google answers a *hidden* automated browser with a captcha
and no results -- measured from a datacenter address and from ordinary home broadband, with
automation tells masked and a real window on screen. Hiding harder does not fix it.

So the app does the opposite, in **Marketing Plan -> Keyword Surfer**. It opens a visible
Chromium with the extension loaded and a profile of its own, searches your keywords one at a
time with a cooldown between them, and when Google asks for a check it **stops and waits for
you** to complete it in that window before carrying on. The profile is kept, so the next run
is not asked again. What you collect -- seed volume, CPC, and related keyword ideas with their
own volumes and similarity -- is shown as you go and exports to CSV.

The extension is downloaded once into your data directory on first use rather than shipped in
the installer.

**A collected run can be the basis of a plan.** The plan brief has a **Keyword data**
dropdown listing your finished runs; pick one and the SEO plan is clustered and sequenced
around those figures — grouped by similarity, ordered by volume, with CPC read as the
commercial-intent signal that decides whether a term gets a landing page or a blog post.
Each cluster reports its summed volume, so the plan can be checked against its own data.
Google Ads credentials, if you have them, still win: an attached run is used only when the
official tier returns nothing.

A second, silent pass also runs after a plan is generated, merging any Surfer figures it can
get into the plan's keyword sheet without overwriting measured Google Ads numbers. That one is
unattended, so it is usually blocked; **Settings -> Keyword Surfer proxy** takes a residential
proxy if you have one. Leaving it empty costs only what that pass would have added -- the tab
above is the reliable way to collect Surfer data.

Every part of the result — the composed plan, the keyword research, and the SEO, social and
ads plans — is written to disk as both Markdown and Word, plus the keyword table as CSV and
Excel. The **Save a copy** row under the plan opens any of them.

### The reference index

Only needed when plans are built locally — a configured `MARKETING_PLAN_SPACE` does its own
grounding and downloads nothing.

The Marketing Plan tool grounds its advice in a library of marketing books, stored as a
searchable index of about 104,000 passages. That index is roughly **1.1 GB** — too big to put
in an installer, so it lives in a **private Hugging Face Dataset** and the app downloads it
once, on your first plan, using your own token.

To set it up:

```bash
python scripts/rag/compact_index.py
```

```bash
python scripts/rag/publish_index.py --repo your-username/dm-rag-index
```

Then set `MARKETING_PLAN_RAG_DATASET` to that repo id.

The first script is worth running even if you never publish: the index ships from Chroma with
a full-text keyword index the app never queries — a second copy of every passage plus an
inverted index. Dropping it takes the folder from **2.4 GB to 1.1 GB** with *identical*
retrieval, verified by comparing the exact passages and similarity scores returned before and
after. The script backs up first and restores itself if anything differs.

The dataset is created **private** by default, and stays that way unless you pass `--public`.
Whether the index may be shared depends on the licence of the books it was built from — that's
a decision to make deliberately, not by leaving a flag at its default.

Skip all of this and the tool still works; plans are just written without the retrieval step.

---

## Keeping an eye on it

The repo includes a small standalone monitor, `healthmon/`, that checks the app's
infrastructure, its Spaces and each of its modules, and can schedule itself:

```bash
python -m healthmon health
```

```bash
python -m healthmon install
```

That registers two Windows scheduled tasks: a full check twice a day, and a deeper
end-to-end test weekly. It writes a self-contained HTML report you can open in any browser.
See [`healthmon/README.md`](healthmon/README.md).

---

## Privacy and your data

- **Your work stays on your machine.** Documents, drafts, leads and history live in a
  database file and a folder in your user directory.
- **Your keys are encrypted** using the operating system's own credential protection, not a
  plain text file.
- **Nothing is sent anywhere you didn't connect.** Text goes to the AI provider you
  configured to have it written; posts go to the platforms you connected. There is no
  analytics service watching you and no account with the app's authors.
- **Website scans run from your computer**, only against sites you've proved are yours. If you add
  keys for malware checks, the site's address is sent to those services.
- **The engine only listens locally.** It is not reachable from your network.

---

## Troubleshooting

**"Something needs its own Space."** Blog Writer and Brand Studio run models you deploy yourself. Deploy the
Space and set the matching variable from the table above.

**Publishing says the engine isn't running.** Open **Distribute → Start the engine**. First
start takes a minute or two — it's booting a container. Start it from the app rather than by
hand: the app also keeps the Linux virtual machine awake, and without that it will idle out
and take the engine down with it.

**A tool is slow the first time.** Free Hugging Face Spaces go to sleep when unused and take
a minute to wake. That's normal, not a fault.

**A site can't be verified in Security.** New DNS records can take a while to show up. Wait a few
minutes and press *Verify* again, or use the meta tag instead.

**A deep scan won't start.** Open **Security → Deep scanners** and install Nuclei, or point the app
at your copy of ZAP. The quick scan needs neither.

**Video tools fail to download.** Check `ffmpeg` is present in `resources/ffmpeg/`. It isn't
committed to the repo because of its size and licence.

---

## What this is built on, and their licences

This app is mostly an assembly job. Seven separate projects live under `backend/vendor/`, and
a handful of third-party programs are either shipped in the installer or run as services on
your machine. None of them carry licence files inside this repo, so this section is the
record. If you only ever run this for yourself, none of it constrains you — it matters when
you redistribute.

### The seven vendored projects

| Project | Where it's used | Origin | Licence |
| --- | --- | --- | --- |
| `socialpost` | Social Post, Mastodon Post, Hashtag Suggester, the shared LLM wrapper | Written for this app | MIT, as part of this repo |
| `dmstrategy` | Marketing Plan | Written for this app | MIT, as part of this repo |
| `guestpostsuggester` | Guest Post Suggester | Written for this app | MIT, as part of this repo |
| `tutorialmaker` | TutorialMaker | Written for this app | MIT, as part of this repo |
| `docmaker` | DocuMaker | Own Hugging Face Space, pulled in as a git subtree | **MIT** (declared in the Space's own README) |
| `topicscout` | Topic Scout | Merge of two projects — see below | **MIT** (both parts) |
| `leadgen` | Lead Gen Agent, Outreach CRM | Reimplementation of a GPLv3 project's workflow — see below | Needs your attention |

**`topicscout` is a merge of two upstreams.** The ranking engine, evidence model and signal
tracking come from TrendScout, a Streamlit app written for this project. The social and
consumer discovery feeds — Reddit RSS, Google Trends RSS, YouTube search, TikTok Creative
Center, Amazon Best Sellers — plus the bilingual sentiment lexicon are ported from
[TrendScope](https://github.com/mamboyepez17/trendscope), which is **MIT licensed**. MIT is
compatible with this repo's licence; it asks only that the copyright notice travel with the
code, which is what this entry is for.

**`leadgen` follows [OpenOutreach](https://github.com/eracle/OpenOutreach), which is
GPLv3.** The pipeline shape (discover → qualify → find and verify email → draft → send →
agentic follow-up), the Campaign/Lead/Deal/Task data model, the deal-state machine and the
explore/exploit qualifier are all deliberately faithful to it — the source comments say so
throughout. What's here is a reimplementation that replaces OpenOutreach's paid lead database
and email lookup with free backends, not a fork of its code. That distinction is what keeps
this repo MIT: workflow and architecture aren't copyrightable, source code is. **If any
OpenOutreach source was actually copied rather than reimplemented, this directory is a
derivative work and must be GPLv3.** Worth confirming before you redistribute.

### Shipped in the installer

| Thing | Licence | What that means here |
| --- | --- | --- |
| [ffmpeg](https://www.gyan.dev/ffmpeg/builds/) (gyan.dev static build) | **GPL-3.0** | Bundled for DocuMaker and TutorialMaker. Distributors must provide the corresponding source for the exact binary shipped. |
| [Essentia.js](https://github.com/MTG/essentia.js) 0.1.3 | **AGPL-3.0** | Bundled WebAssembly engine for local Music analysis. The full licence is shipped in `resources/essentia/LICENSE`. Keep the app and dependency source and build instructions available to recipients under the applicable terms. |

### Built in from another project

| Thing | Licence | What that means here |
| --- | --- | --- |
| [SiteWarden](https://github.com/vivekchakraverty/sitewarden) 0.4.0 | **MIT** | The Security screen, in `electron/src/main/sitewarden/`. Written by the same author. |

### Downloaded only if you ask

These aren't in the installer. The app fetches them from their official sources when you press
install, and checks the download; ZAP you install yourself.

| Thing | Licence | Used for |
| --- | --- | --- |
| [Nuclei](https://github.com/projectdiscovery/nuclei) and its templates | MIT | Deep scans |
| [OWASP ZAP](https://www.zaproxy.org/) | Apache-2.0 | Deep scans |
| [Eclipse Temurin](https://adoptium.net/) 21 JRE | GPL-2.0 with Classpath Exception | Runs ZAP if you have no Java |

### Services you run yourself

These are never redistributed — you pull the image or run the binary — so their terms are
between you and them, not conditions on this repo.

| Thing | Licence | Worth knowing |
| --- | --- | --- |
| [Activepieces](https://github.com/activepieces/activepieces) `0.86.2` | MIT core; `packages/ee` under a separate commercial licence | The publishing engine. Everything this app touches is the MIT core. |
| [SearXNG](https://github.com/searxng/searxng) | AGPL-3.0 | Private metasearch for lead discovery. Self-hosted, unmodified. |
| [Reacher](https://github.com/reacherhq/check-if-email-exists) | AGPL-3.0 **or** commercial | Email verification. Reacher's own terms say commercial use needs either an AGPL-compatible codebase or a paid licence — if you use the Lead Gen Agent commercially, that's yours to sort out with them. |

### Notable libraries

The Website Builder editor bundles **GrapesJS** (BSD-3-Clause), Tailwind's in-browser build
**@tailwindcss/browser** (MIT) and **Font Awesome 4.7** (CSS MIT, font SIL OFL 1.1).

Other notable dependencies: **faster-whisper** (MIT), **yt-dlp** (Unlicense),
**ChromaDB** (Apache-2.0), **Sentence Transformers** (Apache-2.0), **FastAPI**, **Electron**
and **React** (all MIT).

The AI models are a separate question — most are open-weight (Apache-2.0 or MIT), but a few
carry restrictions, and one image model is non-commercial. See
[The AI](#the-ai) above and the model ids in the source for specifics.

---

## Contributing and licence

Issues and pull requests welcome. [CONTRIBUTING.md](CONTRIBUTING.md) covers how to get a
working checkout, the three checks to run before opening a PR, and how the tools are wired
together if you want to add one. [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) is the short
version of being decent to people.

Found a security problem? Please don't open a public issue —
[SECURITY.md](SECURITY.md) explains how to report it privately and what's in scope.

If you deploy your own Spaces, please don't hardcode them in shared code — use the
environment variables above, so nobody's clone quietly sends traffic to your account.

Released under the **MIT Licence** — see [LICENSE](LICENSE). In short: use it, change it,
ship it commercially, just keep the copyright notice.

That grant covers the application code and the projects under `backend/vendor/` that were
written for it. It does **not** override third-party terms, including Essentia.js's AGPL-3.0
terms for the bundled music analyzer and the GPL-3.0 ffmpeg binaries.
[What this is built on](#what-this-is-built-on-and-their-licences) has the full picture and
the licensing details to review before redistributing an installer.
