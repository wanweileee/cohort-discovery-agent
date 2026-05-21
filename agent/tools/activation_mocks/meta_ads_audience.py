"""Mocked Meta Marketing API custom audience push."""
from __future__ import annotations

import hashlib

from agent.tools.activation_mocks._common import write_log


def _hash(emails: list[str]) -> list[str]:
    return [hashlib.sha256(e.encode("utf-8")).hexdigest() for e in emails[:5]]


def send(campaign_id: str, audience_user_ids: list[str], audience_emails: list[str], campaign: dict) -> dict:
    payload = {
        "endpoint": "POST https://graph.facebook.com/v18.0/act_REDACTED/customaudiences",
        "name": campaign.get("audience_name"),
        "subtype": "CUSTOM",
        "description": campaign.get("creative_brief"),
        "schema": ["EMAIL_SHA256"],
        "data_sample": _hash(audience_emails),
        "audience_size": len(audience_user_ids),
        "destinations": campaign.get("destinations") or ["meta_ads"],
        "exclusion_audiences": campaign.get("exclusion_audiences") or [],
        "external_id": campaign_id,
    }
    fake_id = write_log("meta_ads_audience", payload)
    return {"ok": True, "meta_audience_id": fake_id, "audience_size": len(audience_user_ids)}
