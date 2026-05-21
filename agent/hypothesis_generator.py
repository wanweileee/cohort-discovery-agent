"""Generate behavioral hypotheses about an outcome using Gemini.

Inputs: outcome name + product context.
Outputs: list of {behavioral_pattern, rationale, signals_used, priority_score}.
Side effects: persists each hypothesis to `agent_state.hypotheses`.

Safety: every Gemini call goes through `gemini_client.safe_generate` so a
safety block returns None instead of crashing. On block we log + return [].
"""
from __future__ import annotations

import logging
from pathlib import Path

from agent import state_manager
from agent.tools import bigquery_tool
from agent.tools.config_loader import load_config
from agent.tools.gemini_client import extract_json, safe_generate

_log = logging.getLogger(__name__)
_cfg = load_config()
_PROMPT_PATH = Path(__file__).parent / "prompts" / "hypothesis_gen.txt"


def _render_prompt(outcome: str, recent_patterns: list[str]) -> str:
    product = _cfg["product"]
    plans_summary = ", ".join(
        f"{p['name']}(${p['monthly_price']}/mo)" for p in product["plans"]
    )
    template = _PROMPT_PATH.read_text(encoding="utf-8")
    schema = bigquery_tool.get_schema_summary()
    recent = "\n".join(f"  - {p}" for p in recent_patterns[:30]) or "  (none yet)"
    return (
        template
        .replace("{{product_description}}", product["description"])
        .replace("{{outcome}}", outcome)
        .replace("{{plans_summary}}", plans_summary)
        .replace("{{features}}", ", ".join(product["key_features"]))
        .replace("{{user_types}}", ", ".join(product["user_types"]))
        .replace("{{schema_summary}}", schema)
        .replace("{{recent_history}}", recent)
    )


def generate(outcome: str = "free_to_paid_14d") -> list[dict]:
    recent = state_manager.recent_hypothesis_patterns(outcome, days=30)
    prompt = _render_prompt(outcome, recent)

    text = safe_generate(prompt, temperature=_cfg["model"]["temperature_hypothesis"])
    if not text:
        _log.warning("Hypothesis generation blocked or empty.")
        return []

    try:
        hypotheses = extract_json(text)
    except Exception as e:
        _log.warning("Hypothesis JSON parse failed: %s\nRaw: %s", e, text[:500])
        return []

    if not isinstance(hypotheses, list):
        _log.warning("Hypothesis output is not a list: %r", type(hypotheses))
        return []

    # Persist + attach IDs
    enriched = []
    for h in hypotheses[:10]:
        if not isinstance(h, dict) or "behavioral_pattern" not in h:
            continue
        hid = state_manager.save_hypothesis(outcome, h)
        h["hypothesis_id"] = hid
        enriched.append(h)
    return enriched
