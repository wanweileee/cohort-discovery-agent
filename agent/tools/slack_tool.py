"""Thin Slack client used by approval_router + activation_executor.

SLACK_MODE=mock (env) skips real posts and prints to stdout. Useful for
local dev when the Slack app isn't set up yet.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from agent.tools.config_loader import load_config
from agent.tools.secrets import get_secret

_log = logging.getLogger(__name__)
_cfg = load_config()

_MODE = os.environ.get("SLACK_MODE", "live")
_CHANNEL_DEFAULT = _cfg["slack"]["channel"]


def _client() -> WebClient | None:
    if _MODE == "mock":
        return None
    try:
        token = get_secret(_cfg["slack"]["bot_token_secret"])
    except Exception as e:
        _log.warning("Could not fetch Slack token: %s — falling back to mock mode.", e)
        return None
    return WebClient(token=token)


def post_message(blocks: list[dict], text_fallback: str, channel: str | None = None) -> dict[str, Any]:
    """Post a blocks message. Returns the Slack response (or a mock dict)."""
    target = channel or _CHANNEL_DEFAULT
    cli = _client()
    if cli is None:
        print(f"[slack:mock] would post to {target}: {text_fallback}")
        print(json.dumps(blocks, indent=2)[:600])
        return {"ok": True, "ts": "mock_ts", "channel": target}

    try:
        resp = cli.chat_postMessage(channel=target, text=text_fallback, blocks=blocks)
        return resp.data
    except SlackApiError as e:
        _log.warning("Slack post failed: %s", e.response.get("error"))
        return {"ok": False, "error": str(e)}


def post_thread_reply(thread_ts: str, text: str, channel: str | None = None) -> dict[str, Any]:
    target = channel or _CHANNEL_DEFAULT
    cli = _client()
    if cli is None:
        print(f"[slack:mock] thread reply to {thread_ts}: {text}")
        return {"ok": True}
    try:
        resp = cli.chat_postMessage(channel=target, thread_ts=thread_ts, text=text)
        return resp.data
    except SlackApiError as e:
        return {"ok": False, "error": str(e)}
