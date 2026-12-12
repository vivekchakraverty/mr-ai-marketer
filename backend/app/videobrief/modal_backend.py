"""The Modal app the Video Brief tool deploys into the *user's own* Modal workspace.

WHAT RUNS HERE. Plain Qwen3-8B under vLLM, nothing fine-tuned. The quality comes from the prompt, which is built
app-side (briefs.py): the exact field list plus three real top-performing briefs from the same niche. In a blind
test on 101 held-out accounts that beat a Qwen3-8B fine-tuned on 6.5k tier-labelled briefs 69% of the time, and
tied the real top videos' own briefs, so the fine-tune was dropped. A consequence worth keeping: the container
only ever sees chat messages, so changing the prompt or the examples never needs a redeploy.

WHY vLLM AND AN L40S. One request asks for several candidate briefs of up to 1,500 tokens each, and the best one is
picked app-side. vLLM samples all of them in one batched pass: about 15 s warm for four on an L40S (measured).
transformers' generate would take minutes for the same. The 8B model in bf16 needs ~16 GB, so a T4 can't hold it.

WHAT IT COSTS. Billed to the user's Modal credits: an L40S is about $1.95/hour while a container is up, so ~1 cent
per warm request; a cold start (about 75 s to load) plus the 5-minute warm window adds roughly 15-20 cents to the
first request of a burst. The weights are public, so building the image needs no Hugging Face token.

Structure mirrors app/emailwriter/modal_backend.py, including the by-value pickling that makes a PyInstaller
build work at all (see build_app).
"""
from __future__ import annotations

import sys

import modal

APP_NAME = "mr-ai-marketer-video-brief"
FUNCTION_NAME = "generate"
MODEL = "Qwen/Qwen3-8B"
GPU_KIND = "L40S"
SCALEDOWN_WINDOW = 300
CALL_TIMEOUT = 600
MAX_NEW_TOKENS = 1500
#: Prompt (3 example briefs ~1,800 tokens + instruction) plus the reply. 8,192 leaves room for long examples.
MAX_MODEL_LEN = 8192


def _build_image() -> modal.Image:
    """vLLM pinned to the version this was measured on; weights baked in so a cold start is a local read."""
    return (
        # Must match the Python this app runs on: a serialized (cloudpickled) function is rejected by Modal when
        # the image's minor version differs, and the packaged build's interpreter is the one that matters.
        modal.Image.debian_slim(python_version=f"{sys.version_info.major}.{sys.version_info.minor}")
        .uv_pip_install("vllm==0.35.0", "huggingface_hub[hf_transfer]")
        .env({"HF_HUB_ENABLE_HF_TRANSFER": "1",
              # Keep vLLM's engine in this process: the function arrives cloudpickled, and a spawned engine
              # subprocess would have to re-import a module that doesn't exist in the container.
              "VLLM_ENABLE_V1_MULTIPROCESSING": "0"})
        .run_commands(f"python -c \"from huggingface_hub import snapshot_download; snapshot_download('{MODEL}')\"")
    )


def _generate(messages: list[dict], n: int = 4, temperature: float = 0.7,
              max_tokens: int = MAX_NEW_TOKENS) -> list[str]:
    """Container-side: n sampled replies to one chat transcript, in one batched pass.

    The engine is cached on `builtins`: this function arrives as a cloudpickled object, and state stashed there
    outlives a single deserialization, so the model loads once per container rather than once per request.
    """
    import builtins

    from vllm import LLM, SamplingParams

    state = getattr(builtins, "_videobrief_state", None)
    if state is None:
        state = {}
        builtins._videobrief_state = state  # type: ignore[attr-defined]
    if "llm" not in state:
        state["llm"] = LLM(model=MODEL, dtype="bfloat16", max_model_len=MAX_MODEL_LEN,
                           gpu_memory_utilization=0.90, enable_prefix_caching=True)
    llm = state["llm"]
    prompt = llm.get_tokenizer().apply_chat_template(messages, tokenize=False, add_generation_prompt=True,
                                                     enable_thinking=False)
    sp = SamplingParams(n=max(1, min(int(n), 8)), temperature=float(temperature), top_p=0.9,
                        repetition_penalty=1.05, max_tokens=int(max_tokens))
    return [o.text for o in llm.generate([prompt], sp, use_tqdm=False)[0].outputs]


def build_app() -> modal.App:
    """A deployable App. No secrets: the weights are public and the examples never reach the container."""
    # `serialized=True` alone is NOT enough: cloudpickle pickles functions from importable modules by reference,
    # a pointer to `app.videobrief.modal_backend`, which doesn't exist in the container. Registering the module
    # ships the code by value. Must be modal's vendored cloudpickle.
    from modal._vendor import cloudpickle

    cloudpickle.register_pickle_by_value(sys.modules[__name__])
    app = modal.App(APP_NAME)
    app.function(
        name=FUNCTION_NAME,
        image=_build_image(),
        gpu=GPU_KIND,
        timeout=CALL_TIMEOUT,
        scaledown_window=SCALEDOWN_WINDOW,
        serialized=True,
        include_source=False,  # never mount local .py files: there are none in a PyInstaller freeze
    )(_generate)
    return app
