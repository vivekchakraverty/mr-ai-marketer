"""Website Builder: one bounded text completion per ZeroGPU call.

This Space deliberately knows nothing about websites. The desktop app owns the prompts and
breaks a page into units small enough to each finish inside ONE `@spaces.GPU` call — a plan,
then one call per section, then one call per rewrite. All this Space does is run a single
completion and guarantee it fits the slot it asked for.

WHY THE SPLIT, AND WHY HERE. A whole landing page from a 7B coder model is 4-8k tokens:
several minutes of generation, far past any ZeroGPU per-call cap, and one failure late in the
run throws the lot away. A section is 400-1400 tokens. Each call then:

  * declares a `duration` sized to its own token budget (a callable, not a flat 60s), which
    keeps it under the visitor's per-call cap, stops it reserving quota it won't use, and
    ranks it higher in the node queue;
  * is clamped twice so it cannot overrun that declaration — `max_new_tokens` is cut to what
    the slot can produce at the measured-conservative rate, and `max_time` stops generation
    a margin before the slot ends whatever the rate turns out to be;
  * reports `finish_reason` so the caller can retry a truncated section as a smaller unit
    rather than receiving half a <section> silently.

The GPU entry point is the whole completion, not a per-token or per-chunk helper: each entry
costs a queue pass, a worker attach and a pickle round trip, so splitting finer than "one
unit of the page" would add overhead and a new way to stall half-way.

Quota is the caller's. The app calls this with the user's own Hugging Face token, so each
call draws on their ZeroGPU allowance, not the Space owner's.
"""
from __future__ import annotations

import json
import math
import os
import time

import gradio as gr
import spaces
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

MODEL_ID = os.environ.get("MODEL_ID", "Qwen/Qwen2.5-Coder-7B-Instruct")

# The per-call ceiling this Space will ever request. Keep it at or below the smallest tier
# cap you expect callers on (see the ZeroGPU docs for current numbers); above it, a call
# fails with "illegal duration" before it runs.
MAX_CALL_SECONDS = int(os.environ.get("MAX_CALL_SECONDS", "60"))
# Fixed cost inside the slot that isn't decoding: weights to VRAM on a cold worker, prefill.
OVERHEAD_SECONDS = int(os.environ.get("OVERHEAD_SECONDS", "12"))
# Decode rate to plan with. Deliberately below what a half-GPU slice does for a 7B model in
# bf16, so a slow worker still lands inside the declaration. Raise it once you have measured.
TOKENS_PER_SECOND = float(os.environ.get("TOKENS_PER_SECOND", "25"))
# How long before the slot ends generation is cut off regardless of tokens produced.
SAFETY_SECONDS = 4

MAX_INPUT_CHARS = 24_000

tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
model = AutoModelForCausalLM.from_pretrained(MODEL_ID, torch_dtype=torch.bfloat16)
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
model.to(device)
model.eval()

_cfg_eos = model.generation_config.eos_token_id
EOS_IDS = {tokenizer.eos_token_id, *(_cfg_eos if isinstance(_cfg_eos, list) else [_cfg_eos])} - {None}


def token_cap() -> int:
    """The most new tokens one call can promise to finish within MAX_CALL_SECONDS."""
    return max(64, int((MAX_CALL_SECONDS - OVERHEAD_SECONDS - SAFETY_SECONDS) * TOKENS_PER_SECOND))


def clamp_tokens(max_new_tokens) -> int:
    try:
        n = int(max_new_tokens)
    except (TypeError, ValueError):
        n = 512
    return max(32, min(n, token_cap()))


def call_seconds(system: str, user: str, max_new_tokens) -> int:
    """The duration this call declares: its own budget, never the flat default."""
    n = clamp_tokens(max_new_tokens)
    return min(MAX_CALL_SECONDS, OVERHEAD_SECONDS + SAFETY_SECONDS + math.ceil(n / TOKENS_PER_SECOND))


@spaces.GPU(duration=call_seconds)
def _generate(system: str, user: str, max_new_tokens: int) -> dict:
    n = clamp_tokens(max_new_tokens)
    budget = call_seconds(system, user, max_new_tokens)
    started = time.monotonic()
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    prompt = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = tokenizer(prompt, return_tensors="pt").to(device)
    with torch.inference_mode():
        out = model.generate(
            **inputs,
            max_new_tokens=n,
            # The hard stop: whatever the decode rate, finish before the slot does. Time already
            # spent attaching and prefilling counts against it.
            max_time=max(5.0, budget - SAFETY_SECONDS - (time.monotonic() - started)),
            do_sample=True,
            temperature=0.4,
            top_p=0.9,
            repetition_penalty=1.05,
            pad_token_id=tokenizer.eos_token_id,
        )
    new_ids = out[0][inputs["input_ids"].shape[1]:].cpu()
    produced = int(new_ids.shape[0])
    if produced > 0 and int(new_ids[-1]) in EOS_IDS:
        finish = "stop"
    elif produced >= n:
        finish = "length"
    else:
        finish = "time"
    seconds = round(time.monotonic() - started, 2)
    return {
        "text": tokenizer.decode(new_ids, skip_special_tokens=True),
        "finish_reason": finish,
        "new_tokens": produced,
        "seconds": seconds,
        "declared_seconds": budget,
    }


def complete(system: str, user: str, max_new_tokens: float = 800) -> str:
    """One completion. Returns JSON so the client gets a stable shape, errors included."""
    system = (system or "")[:MAX_INPUT_CHARS]
    user = (user or "")[:MAX_INPUT_CHARS]
    if not user.strip():
        return json.dumps({"error": "Empty prompt."})
    try:
        return json.dumps(_generate(system, user, int(max_new_tokens or 800)))
    except Exception as exc:  # noqa: BLE001 - quota/illegal-duration errors are for the caller to show
        return json.dumps({"error": str(exc)})


def limits() -> str:
    """What one call can do, so the app can size its units to this Space's settings."""
    return json.dumps({
        "model": MODEL_ID,
        "max_call_seconds": MAX_CALL_SECONDS,
        "max_new_tokens": token_cap(),
        "tokens_per_second": TOKENS_PER_SECOND,
    })


with gr.Blocks(title="Website Builder") as demo:
    gr.Markdown(
        "### Website Builder backend\n"
        "Called by the Mr. AI Marketer desktop app, one page section per call. "
        f"Model: `{MODEL_ID}` · up to {token_cap()} tokens per call."
    )
    with gr.Row():
        sys_box = gr.Textbox(label="System", lines=3)
        user_box = gr.Textbox(label="User", lines=6)
    tokens = gr.Number(label="Max new tokens", value=800, precision=0)
    out = gr.Textbox(label="Result (JSON)", lines=12)
    gr.Button("Run").click(complete, [sys_box, user_box, tokens], out, api_name="complete")
    limits_out = gr.Textbox(visible=False)
    gr.Button("Limits", visible=False).click(limits, None, limits_out, api_name="limits")

demo.queue(default_concurrency_limit=4)

if __name__ == "__main__":
    demo.launch()
