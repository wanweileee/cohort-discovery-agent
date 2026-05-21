"""Mocked destination-tool API clients.

Each module exposes `send(payload: dict) -> dict` that writes a realistic
request payload to logs/{tool}.jsonl and returns a fake API response.
Why mocked: actually setting up Braze/OneSignal/Meta Ads/SFDC requires
trial accounts and credentials that don't exist for a 3-day hackathon.
The shape of the payload is real; the wire call is not.
"""

from agent.tools.activation_mocks import (
    braze_email,
    braze_inapp,
    onesignal_push,
    meta_ads_audience,
    salesforce_task,
)

__all__ = [
    "braze_email",
    "braze_inapp",
    "onesignal_push",
    "meta_ads_audience",
    "salesforce_task",
]
