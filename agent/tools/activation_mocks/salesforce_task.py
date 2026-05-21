"""Mocked Salesforce REST API Task creation."""
from __future__ import annotations

from agent.tools.activation_mocks._common import write_log


def send(campaign_id: str, audience_user_ids: list[str], campaign: dict) -> dict:
    t = campaign.get("task_template", {})
    payload = {
        "endpoint": "POST https://yourorg.my.salesforce.com/services/data/v59.0/sobjects/Task",
        "external_id": campaign_id,
        "tasks": [
            {
                "Subject": t.get("subject", ""),
                "Description": t.get("suggested_outreach", ""),
                "ActivityDate": f"+{t.get('due_date_offset_days', 2)}d",
                "AssignedTo": t.get("assignee_role", "csm"),
                "WhoId_user_external_id": uid,
            }
            for uid in audience_user_ids[:25]  # cap to top 25 users for sales workflow
        ],
        "talking_points": t.get("talking_points") or [],
        "audience_size": len(audience_user_ids),
    }
    fake_id = write_log("salesforce_task", payload)
    return {"ok": True, "salesforce_batch_id": fake_id, "tasks_created": min(len(audience_user_ids), 25)}
