"""Mocked OneSignal /notifications for push delivery."""
from __future__ import annotations

from agent.tools.activation_mocks._common import write_log


def send(campaign_id: str, audience_user_ids: list[str], campaign: dict) -> dict:
    variants = campaign.get("variants") or []
    v0 = variants[0] if variants else {}
    payload = {
        "endpoint": "POST https://onesignal.com/api/v1/notifications",
        "app_id": "REDACTED_ONESIGNAL_APP_ID",
        "external_id": campaign_id,
        "include_external_user_ids": audience_user_ids[:5] + (["…"] if len(audience_user_ids) > 5 else []),
        "headings": {"en": v0.get("title")},
        "contents": {"en": v0.get("body")},
        "url": v0.get("deep_link"),
        "delivery_time": campaign.get("send_time"),
        "control_holdout_pct": campaign.get("control_holdout_pct", 10),
        "audience_size": len(audience_user_ids),
    }
    fake_id = write_log("onesignal_push", payload)
    return {"ok": True, "onesignal_notification_id": fake_id, "audience_size": len(audience_user_ids)}
