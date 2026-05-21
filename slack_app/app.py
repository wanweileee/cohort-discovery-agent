"""Slack approval webhook (Bolt for Python on FastAPI).

Two action_ids the approval message posts:
  - approve_campaign  → kicks off activation_executor, posts confirmation in thread
  - reject_campaign   → marks the campaign rejected, posts ack

Deploy as a Cloud Run service. Set the request URL on your Slack app's
"Interactivity & Shortcuts" page to `https://<service-url>/slack/events`.

Local dev: `uvicorn slack_app.app:app --reload --port 8001` + `ngrok http 8001`.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from slack_bolt import App
from slack_bolt.adapter.fastapi import SlackRequestHandler

from agent import activation_executor, state_manager
from agent.tools import slack_tool
from agent.tools.config_loader import load_config
from agent.tools.secrets import get_secret

_log = logging.getLogger(__name__)
_cfg = load_config()

try:
    _bot_token = get_secret(_cfg["slack"]["bot_token_secret"])
    _signing_secret = get_secret(_cfg["slack"]["signing_secret_secret"])
except Exception as e:
    _log.warning("Slack secrets unavailable — webhook will start but cannot verify signatures: %s", e)
    _bot_token = "xoxb-disabled"
    _signing_secret = "disabled"

bolt = App(token=_bot_token, signing_secret=_signing_secret)


@bolt.action("approve_campaign")
def handle_approve(ack, body, client, logger):
    ack()
    campaign_id = body["actions"][0]["value"]
    user_id = body["user"]["id"]
    channel_id = body["channel"]["id"]
    thread_ts = body["message"]["ts"]

    state_manager.mark_approval_decision(campaign_id, "approved", decided_by=user_id)
    state_manager.save_decision(campaign_id, decided_by=user_id, decision="approve")

    result = activation_executor.execute_from_campaign_id(campaign_id)
    confirmation = result.get("confirmation", f"Activation result: {result}")
    slack_tool.post_thread_reply(thread_ts=thread_ts, text=confirmation, channel=channel_id)


@bolt.action("reject_campaign")
def handle_reject(ack, body, client, logger):
    ack()
    campaign_id = body["actions"][0]["value"]
    user_id = body["user"]["id"]
    channel_id = body["channel"]["id"]
    thread_ts = body["message"]["ts"]

    state_manager.mark_approval_decision(campaign_id, "rejected", decided_by=user_id)
    state_manager.save_decision(campaign_id, decided_by=user_id, decision="reject")
    slack_tool.post_thread_reply(thread_ts=thread_ts, text=f"❌ Rejected by <@{user_id}>. Campaign archived.", channel=channel_id)


@bolt.action("view_details")
def handle_view(ack, body, logger):
    # Slack handles the URL navigation natively; we just acknowledge.
    ack()


app = FastAPI()
_handler = SlackRequestHandler(bolt)


@app.post("/slack/events")
async def slack_events(req: Request):
    return await _handler.handle(req)


@app.get("/healthz")
def healthz():
    return {"ok": True}
