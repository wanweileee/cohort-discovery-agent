"""Mocked Braze in-app message configuration."""
from __future__ import annotations

from agent.tools.activation_mocks._common import write_log


def send(campaign_id: str, audience_user_ids: list[str], campaign: dict) -> dict:
    payload = {
        "endpoint": "POST https://rest.iad-01.braze.com/messages/schedule (in_app_message)",
        "campaign_id": campaign_id,
        "trigger": campaign.get("trigger"),
        "dismiss_after_seen": campaign.get("dismiss_after_seen", True),
        "targeting_rule": campaign.get("targeting_rule"),
        "messages": campaign.get("variants") or [],
        "control_holdout_pct": campaign.get("control_holdout_pct", 10),
        "audience_size": len(audience_user_ids),
    }
    fake_id = write_log("braze_inapp", payload)
    return {"ok": True, "braze_message_id": fake_id, "audience_size": len(audience_user_ids)}
