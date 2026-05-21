"""Route a scored cohort to Slack for human approval.

For MVP every cohort goes to a single-approver tier (BUILD_SPEC §2.7).
The Slack message format adapts to the campaign's channel — the preview
shows what the human is approving (email subject+body, in-app headline,
sales task summary, etc).
"""
from __future__ import annotations

import logging

from agent import state_manager
from agent.tools import slack_tool
from agent.tools.config_loader import load_config

_log = logging.getLogger(__name__)
_cfg = load_config()


def _campaign_preview_blocks(channel: str, campaign: dict) -> list[dict]:
    """Channel-specific preview snippet for the Slack message."""
    variants = campaign.get("variants") or []
    v0 = variants[0] if variants else {}

    if channel == "email":
        return [
            {"type": "section", "text": {"type": "mrkdwn", "text": f"*Subject:* {v0.get('subject', '—')}\n*Body:* {v0.get('body', '—')[:280]}\n*CTA:* {v0.get('cta', '—')}"}}
        ]
    if channel == "in_app_message":
        return [
            {"type": "section", "text": {"type": "mrkdwn", "text": f"*Headline:* {v0.get('headline', '—')}\n*Body:* {v0.get('body', '—')}\n*CTA:* {v0.get('cta_text', '—')}\n*Trigger:* {campaign.get('trigger', '—')}"}}
        ]
    if channel == "push_notification":
        return [
            {"type": "section", "text": {"type": "mrkdwn", "text": f"*Title:* {v0.get('title', '—')}\n*Body:* {v0.get('body', '—')}\n*Deep link:* {v0.get('deep_link', '—')}"}}
        ]
    if channel == "paid_ad_audience":
        return [
            {"type": "section", "text": {"type": "mrkdwn", "text": f"*Audience:* {campaign.get('audience_name', '—')}\n*Destinations:* {', '.join(campaign.get('destinations') or [])}\n*Creative brief:* {campaign.get('creative_brief', '—')[:280]}"}}
        ]
    if channel == "sales_task":
        t = campaign.get("task_template", {})
        return [
            {"type": "section", "text": {"type": "mrkdwn", "text": f"*Task:* {t.get('subject', '—')}\n*Assignee:* {t.get('assignee_role', 'csm')}\n*Talking points:* {', '.join(t.get('talking_points') or [])[:280]}"}}
        ]
    return [{"type": "section", "text": {"type": "mrkdwn", "text": f"(no preview for channel `{channel}`)"}}]


def _build_blocks(candidate: dict, campaign_id: str, detail_page_url: str) -> list[dict]:
    h = candidate["hypothesis"]
    s = candidate["stats"]
    sc = candidate["score"]
    cs = candidate["channel_choice"]
    cohort_name = h.get("behavioral_pattern", "Unnamed cohort")[:80]

    header = {
        "type": "header",
        "text": {"type": "plain_text", "text": f"🎯 New cohort discovered: {cohort_name}"},
    }
    summary = {
        "type": "section",
        "text": {
            "type": "mrkdwn",
            "text": (
                f"*Size:* {s['n']} users    *Lift:* {s['lift']:.2f}x baseline\n"
                f"*Projected ARR:* ${sc['projected_arr']:,.0f}\n"
                f"*Confidence:* p={s['p_value']:.4f}  (CI: [{s['lift_ci_95'][0]:.2f}, {s['lift_ci_95'][1]:.2f}])\n"
                f"*Recommended channel:* `{cs['primary_channel']}` — {cs['rationale']}"
            ),
        },
    }
    rationale_block = {
        "type": "section",
        "text": {"type": "mrkdwn", "text": f"> _{h.get('rationale', '')}_"},
    }
    preview = _campaign_preview_blocks(cs["primary_channel"], candidate["campaign"])
    actions = {
        "type": "actions",
        "elements": [
            {
                "type": "button",
                "text": {"type": "plain_text", "text": "✅ Approve & Launch"},
                "style": "primary",
                "value": campaign_id,
                "action_id": "approve_campaign",
            },
            {
                "type": "button",
                "text": {"type": "plain_text", "text": "📄 View full details"},
                "url": detail_page_url,
                "action_id": "view_details",
            },
            {
                "type": "button",
                "text": {"type": "plain_text", "text": "❌ Reject"},
                "style": "danger",
                "value": campaign_id,
                "action_id": "reject_campaign",
            },
        ],
    }
    return [header, summary, rationale_block, {"type": "divider"}, *preview, actions]


def route(candidate: dict, detail_page_url: str) -> str:
    """Persist the campaign, post Slack message, write Firestore pending_approvals doc.
    Returns the campaign_id."""
    cohort_id = candidate["cohort_id"]
    channel = candidate["channel_choice"]["primary_channel"]

    campaign_id = state_manager.save_campaign_draft(
        cohort_id=cohort_id,
        channel=channel,
        campaign=candidate["campaign"],
        detail_page_url=detail_page_url,
    )
    blocks = _build_blocks(candidate, campaign_id, detail_page_url)
    text_fallback = f"New cohort: {candidate['hypothesis'].get('behavioral_pattern', '')[:80]}"
    resp = slack_tool.post_message(blocks=blocks, text_fallback=text_fallback)

    state_manager.write_pending_approval(campaign_id, {
        "cohort_id": cohort_id,
        "channel": channel,
        "detail_page_url": detail_page_url,
        "slack_channel": resp.get("channel"),
        "slack_ts": resp.get("ts"),
    })

    return campaign_id
