"""The Modal app the Caption Writer deploys into the *user's own* Modal workspace.

WHAT RUNS HERE. `fbig-caption-qwen3-8b-v2`: Qwen3-8B fine-tuned (LoRA, merged to bf16) on Facebook and Instagram
captions from the FB + IG niche scraper, conditioned on a performance tier and on the brief's rules (length, hashtag
and emoji counts, call to action, question). It is always asked for the top tier. The repo is gated with automatic
approval, so the image build downloads it with the user's own HF token, after they click Agree once.

WHY BEST-OF-8 ON vLLM. Measured offline, one sample met every rule of the brief 71% of the time and the first of
eight that did, 98%. vLLM samples all eight in one batched pass over a shared prompt, so eight cost little more
than one: about 2.4 s warm on an L40S. Picking happens app-side (captions.py).

The container is generic: chat messages in, n samples out. Structure and the pickling trap are as in
app/videobrief/modal_backend.py.
"""
from __future__ import annotations

import os
import sys

import modal

APP_NAME = "mr-ai-marketer-caption-writer"
FUNCTION_NAME = "generate"
MODEL = os.environ.get("CAPTION_WRITER_MODEL", "").strip() or "vivekchakraverty/fbig-caption-qwen3-8b-v2"
MODEL_PAGE = f"https://huggingface.co/{MODEL}"
GPU_KIND = "L40S"
SCALEDOWN_WINDOW = 300
CALL_TIMEOUT = 600
MAX_NEW_TOKENS = 400


def _build_image(secret: modal.Secret) -> modal.Image:
    """Weights baked in with the user's HF token, so a gated repo they haven't agreed to fails here, at setup."""
    return (
        # The Python minor must match the app's: Modal rejects a serialized function otherwise.
        modal.Image.debian_slim(python_version=f"{sys.version_info.major}.{sys.version_info.minor}")
        .uv_pip_install("vllm==0.35.0", "huggingface_hub[hf_transfer]")
        .env({"HF_HUB_ENABLE_HF_TRANSFER": "1", "VLLM_ENABLE_V1_MULTIPROCESSING": "0"})
        .run_commands(f"python -c \"from huggingface_hub import snapshot_download; snapshot_download('{MODEL}')\"",
                      secrets=[secret])
    )


def _generate(messages: list[dict], n: int = 8, temperature: float = 0.8,
              max_tokens: int = MAX_NEW_TOKENS) -> list[str]:
    """Container-side: n sampled captions for one chat transcript. Engine cached on builtins (see videobrief)."""
    import builtins

    from vllm import LLM, SamplingParams

    state = getattr(builtins, "_captionwriter_state", None)
    if state is None:
        state = {}
        builtins._captionwriter_state = state  # type: ignore[attr-defined]
    if "llm" not in state:
        state["llm"] = LLM(model=MODEL, dtype="bfloat16", max_model_len=2048, gpu_memory_utilization=0.90,
                           enable_prefix_caching=True)
    llm = state["llm"]
    prompt = llm.get_tokenizer().apply_chat_template(messages, tokenize=False, add_generation_prompt=True,
                                                     enable_thinking=False)
    sp = SamplingParams(n=max(1, min(int(n), 16)), temperature=float(temperature), top_p=0.95,
                        repetition_penalty=1.05, max_tokens=int(max_tokens))
    return [o.text.strip() for o in llm.generate([prompt], sp, use_tqdm=False)[0].outputs]


def build_app(hf_token: str) -> modal.App:
    """A deployable App; the HF token is inlined (Secret.from_dict) so nobody runs `modal secret create`."""
    from modal._vendor import cloudpickle

    cloudpickle.register_pickle_by_value(sys.modules[__name__])
    secret = modal.Secret.from_dict({"HF_TOKEN": hf_token or ""})
    app = modal.App(APP_NAME)
    app.function(
        name=FUNCTION_NAME,
        image=_build_image(secret),
        gpu=GPU_KIND,
        secrets=[secret],
        timeout=CALL_TIMEOUT,
        scaledown_window=SCALEDOWN_WINDOW,
        serialized=True,
        include_source=False,
    )(_generate)
    return app
