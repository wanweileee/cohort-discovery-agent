"""Gemini 3 client factory with safety settings, used everywhere.

Why centralized: safety configuration is policy, not a per-call decision.
Every reasoning step in the agent uses the same safety filters by construction
— no module can accidentally instantiate `GenerativeModel` without them.

Safety blocks return an empty response with `finish_reason`. Call sites must
catch this and continue the cycle (don't crash). See `safe_generate()`.
"""
from __future__ import annotations

import json
import logging
from typing import Any

import vertexai
from vertexai.generative_models import (
    GenerationConfig,
    GenerativeModel,
    HarmBlockThreshold,
    HarmCategory,
)

from agent.tools.config_loader import load_config

_log = logging.getLogger(__name__)
_cfg = load_config()

vertexai.init(project=_cfg["gcp"]["project_id"], location=_cfg["gcp"]["region"])

# Marketing content for B2B SaaS doesn't need to generate hate, dangerous content,
# harassment, or sexual content. Block everything above LOW. Conservative on purpose;
# loosen only with a documented reason.
SAFETY_SETTINGS = {
    HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
    HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
    HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
    HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
}


def get_model(temperature: float = 0.7, model_name: str | None = None) -> GenerativeModel:
    """Return a Gemini model with our standard safety + generation config."""
    name = model_name or _cfg["model"]["name"]
    return GenerativeModel(
        model_name=name,
        safety_settings=SAFETY_SETTINGS,
        generation_config=GenerationConfig(
            temperature=temperature,
            top_p=0.95,
            max_output_tokens=_cfg["model"].get("max_output_tokens", 2048),
        ),
    )


def safe_generate(prompt: str, temperature: float = 0.7) -> str | None:
    """Run a single-turn Gemini call. Returns text, or `None` on safety block.

    Call sites should `if result is None: continue` — never crash on a safety block.
    """
    model = get_model(temperature=temperature)
    response = model.generate_content(prompt)
    try:
        return response.text
    except Exception as e:  # safety block or empty response
        finish_reasons = []
        try:
            for cand in response.candidates:
                finish_reasons.append(getattr(cand, "finish_reason", None))
        except Exception:
            pass
        _log.warning("Gemini returned empty response (finish_reasons=%s err=%s)", finish_reasons, e)
        return None


def extract_json(text: str) -> Any:
    """Parse JSON from a Gemini response, tolerating ```json fences and prose prefixes."""
    if text is None:
        return None
    cleaned = text.strip()
    if cleaned.startswith("```"):
        first_newline = cleaned.find("\n")
        cleaned = cleaned[first_newline + 1 :] if first_newline >= 0 else cleaned[3:]
        if cleaned.rstrip().endswith("```"):
            cleaned = cleaned.rstrip()[:-3]
    cleaned = cleaned.strip()
    # Fallback: scan for the first { or [
    if cleaned and cleaned[0] not in "{[":
        for i, ch in enumerate(cleaned):
            if ch in "{[":
                cleaned = cleaned[i:]
                break
    return json.loads(cleaned)
