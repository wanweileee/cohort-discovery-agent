"""Mocked Braze /campaigns/create + /users/track for an email send."""
from __future__ import annotations

from agent.tools.activation_mocks._common import write_log


def send(campaign_id: str, audience_user_ids: list[str], campaign: dict) -> dict:
    payload = {
        "endpoint": "POST https://rest.iad-01.braze.com/campaigns/create",
        "campaign_id": campaign_id,
        "external_send_id": campaign_id,
        "channel": "email",
        "schedule": {"time": campaign.get("send_time", "Tuesday 10am user-local"), "in_local_time": True},
        "messages": [
            {
                "variant_id": v.get("id"),
                "subject": v.get("subject"),
                "body": v.get("body"),
                "cta": v.get("cta"),
                "cta_url": v.get("cta_url"),
            }
            for v in (campaign.get("variants") or [])
        ],
        "ab_split": campaign.get("ab_split", "50/50"),
        "control_holdout_pct": campaign.get("control_holdout_pct", 10),
        "audience_size": len(audience_user_ids),
    }
    fake_id = write_log("braze_email", payload)
    return {"ok": True, "braze_campaign_id": fake_id, "audience_size": len(audience_user_ids)}
