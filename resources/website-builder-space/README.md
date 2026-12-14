---
title: Website Builder
emoji: "🏝️"
colorFrom: yellow
colorTo: blue
sdk: gradio
sdk_version: 6.18.0
app_file: app.py
python_version: "3.12"
pinned: false
license: mit
---

# Website Builder (ZeroGPU)

The model behind Mr. AI Marketer's **Website Builder** screen. It runs
[Qwen2.5-Coder-7B-Instruct](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct)
(Apache-2.0) on **ZeroGPU** and exposes one endpoint, `/complete(system, user, max_new_tokens)`.

## Every task fits in one ZeroGPU call

A whole landing page is too much text for one GPU call, so the desktop app never asks for
one. It splits the work into units that each finish inside a single `@spaces.GPU` call:

| Unit | Calls | Typical output |
| --- | --- | --- |
| Plan the page (name, colours, section list) | 1 | ~400 tokens |
| Write one section (hero, features, FAQ…) | 1 per section | 400–1,300 tokens |
| Rewrite one section from an instruction | 1 | same as the section |

Lists that would be too long for one call (eight features, ten FAQs) are split by the app
into continuation sections before anything is sent. This Space then makes sure each call
cannot overrun the slot it asked for:

- `duration` is computed per call from the token budget instead of the flat 60 s default,
  so short calls reserve less quota and queue sooner.
- `max_new_tokens` is clamped to what the slot can produce at `TOKENS_PER_SECOND`.
- `max_time` stops generation a few seconds before the slot ends, whatever the real speed.
- The result reports `finish_reason` (`stop`, `length` or `time`), so the app can retry a cut-off
  section as a smaller unit instead of getting half a `<section>`.

`/limits` returns the model, the per-call ceiling and the token cap, so the app can size
its units to whatever this Space is set to.

## Deploying it

**From the app (one click).** Open Create → Website Builder and press **Set it up for me**
(also in Settings → Writer Spaces). The app takes the Hugging Face token you saved in
Settings and:

1. checks the account is PRO, because only PRO accounts can host ZeroGPU Spaces;
2. creates `<you>/mr-ai-marketer-website-builder` as a public Gradio Space;
3. switches it to ZeroGPU hardware, on every run, so re-running after upgrading to PRO fixes
   a Space that was left on CPU;
4. uploads this folder, the copy that ships inside the app;
5. follows the build until the Space reports running, and saves its id to Settings.

The token needs **write** access. Pressing the button again re-uploads the code, which is
also how a Space picks up a newer version of this folder after an app update.

**By hand.** Create a Gradio Space with ZeroGPU hardware, upload these files, and paste its id
into Settings → Writer Spaces → Website Builder.

The Space holds no secrets. The app calls it with **your** Hugging Face token, so each call
draws on your own ZeroGPU quota.

## Variables

| Name | Default | Purpose |
| --- | --- | --- |
| `MODEL_ID` | `Qwen/Qwen2.5-Coder-7B-Instruct` | Any chat model with a chat template. A 14B coder writes better pages but decodes slower: lower `TOKENS_PER_SECOND` with it. |
| `MAX_CALL_SECONDS` | `60` | The most a single call will request. Keep it at or under the lowest per-call cap your users are on. |
| `TOKENS_PER_SECOND` | `25` | The decode rate calls are planned with. Conservative; raise it once you've measured. |
| `OVERHEAD_SECONDS` | `12` | Time inside a call that isn't generation (warming the worker, reading the prompt). |
