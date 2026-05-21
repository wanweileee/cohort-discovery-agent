"""Centralized secret retrieval via Google Secret Manager.

All API keys, tokens, and signing secrets are stored in Secret Manager.
Never `.env`, never environment variables, never config files. This module
is the single place where secrets cross the boundary into application code.

Why: the hackathon submission requires a public repo. Committed `.env` files
and hardcoded tokens are common disqualifiers. Routing every secret through
this one function makes the leak surface tiny and obvious.
"""
from functools import lru_cache

from google.cloud import secretmanager

from agent.tools.config_loader import load_config

_client = secretmanager.SecretManagerServiceClient()
_PROJECT_ID = load_config()["gcp"]["project_id"]


@lru_cache(maxsize=32)
def get_secret(secret_id: str, version: str = "latest") -> str:
    """Fetch a secret payload. Cached for the lifetime of the process."""
    name = f"projects/{_PROJECT_ID}/secrets/{secret_id}/versions/{version}"
    response = _client.access_secret_version(request={"name": name})
    return response.payload.data.decode("UTF-8")
