"""Multi-channel campaign drafter.

One prompt per channel — keeps each prompt tight to that channel's
constraints (push has char limits; sales tasks need talking points; etc).

Safety: if Gemini blocks, we return a minimal stub so downstream code
doesn't crash. The stub is labeled `_blocked: true` so the detail page
can flag it for the human reviewer instead of silently shipping garbage.
"""
from __future__ import annotations

import logging
from pathlib import Path

from agent.tools.config_loader import load_config
from agent.tools.gemini_client import extract_json, safe_generate

_log = logging.getLogger(__name__)
_cfg = load_config()
_PROMPTS_DIR = Path(__file__).parent / "prompts"

_TEMPLATE_BY_CHANNEL = {
    "email": "campaign_draft_email.txt",
    "in_app_message": "campaign_draft_inapp.txt",
    "push_notification": "campaign_draft_push.txt",
    "paid_ad_audience": "campaign_draft_paid_ad.txt",
    "sales_task": "campaign_draft_sales_task.txt",
}


def _render(channel: str, candidate: dict) -> str:
    name = _TEMPLATE_BY_CHANNEL.get(channel)
    if not name:
        raise ValueError(f"Unsupported channel: {channel}")
    tpl = (_PROMPTS_DIR / name).read_text(encoding="utf-8")
    h = candidate["hypothesis"]
    s = candidate["stats"]
    return (
        tpl
        .replace("{{product_name}}", _cfg["product"]["name"])
        .replace("{{product_description}}", _cfg["product"]["description"])
        .replace("{{brand_voice}}", _cfg["product"]["brand_voice"])
        .replace("{{pattern}}", h.get("behavioral_pattern", ""))
        .replace("{{rationale}}", h.get("rationale", ""))
        .replace("{{cohort_size}}", str(s.get("n", "")))
        .replace("{{lift}}", f"{s.get('lift', 0):.1f}")
        .replace("{{user_tier}}", candidate.get("channel_choice", {}).get("signals", {}).get("dominant_user_tier", "mixed"))
    )


def draft(candidate: dict, channel: str) -> dict:
    prompt = _render(channel, candidate)
    text = safe_generate(prompt, temperature=_cfg["model"]["temperature_campaign"])
    if not text:
        _log.warning("Campaign draft blocked for channel %s", channel)
        return {"channel": channel, "_blocked": True, "variants": []}

    try:
        payload = extract_json(text)
    except Exception as e:
        _log.warning("Campaign JSON parse failed (%s): %s\nRaw: %s", channel, e, text[:400])
        return {"channel": channel, "_parse_failed": True, "raw": text[:400]}

    if not isinstance(payload, dict):
        return {"channel": channel, "_parse_failed": True, "raw_type": str(type(payload))}

    payload.setdefault("channel", channel)
    return payload
