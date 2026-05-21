"""Fivetran REST + MCP integration.

Two demo-visible functions:
  - list_connectors()      → shows the connected sources at start of demo
  - get_sync_status(...)   → shows when each was last synced

If FIVETRAN_API_KEY isn't in Secret Manager, both functions return a
hardcoded "demo" snapshot so the demo still works without live creds.

Note: we hit the Fivetran REST API directly via `requests` rather than a
"fivetran-api-client" pip package — that package is not maintained as a
versioned PyPI release. The REST API is simple and stable.
"""
from __future__ import annotations

import base64
import logging
from typing import Any

import requests

from agent.tools.config_loader import load_config
from agent.tools.secrets import get_secret

_log = logging.getLogger(__name__)
_cfg = load_config()
_FT = _cfg["fivetran"]


def _auth_header() -> str | None:
    try:
        key = get_secret(_FT["api_key_secret"])
        secret = get_secret(_FT["api_secret_secret"])
    except Exception as e:
        _log.warning("Fivetran creds unavailable, using demo snapshot. (%s)", e)
        return None
    if "PLACEHOLDER" in key or "PLACEHOLDER" in secret:
        return None
    token = base64.b64encode(f"{key}:{secret}".encode()).decode()
    return f"Basic {token}"


def _demo_snapshot() -> list[dict[str, Any]]:
    return [
        {
            "id": "demo_stripe",
            "service": "stripe",
            "schema": "raw_stripe",
            "status": "connected",
            "succeeded_at": "2026-05-22T17:54:00Z",
            "sync_frequency": 15,
        },
        {
            "id": "demo_hubspot",
            "service": "hubspot",
            "schema": "raw_hubspot",
            "status": "connected",
            "succeeded_at": "2026-05-22T17:46:00Z",
            "sync_frequency": 15,
        },
        {
            "id": "demo_segment",
            "service": "segment",
            "schema": "raw_events",
            "status": "connected",
            "succeeded_at": "2026-05-22T17:58:00Z",
            "sync_frequency": 5,
        },
    ]


def list_connectors() -> list[dict[str, Any]]:
    auth = _auth_header()
    if not auth:
        return _demo_snapshot()
    group = _FT.get("group_id")
    if not group or "REPLACE" in group:
        _log.info("No Fivetran group_id configured, using demo snapshot.")
        return _demo_snapshot()
    try:
        url = f"{_FT['base_url']}/groups/{group}/connectors"
        r = requests.get(url, headers={"Authorization": auth}, timeout=10)
        r.raise_for_status()
        data = r.json().get("data", {}).get("items", [])
        return [
            {
                "id": c.get("id"),
                "service": c.get("service"),
                "schema": c.get("schema"),
                "status": (c.get("status") or {}).get("setup_state"),
                "succeeded_at": c.get("succeeded_at"),
                "sync_frequency": c.get("sync_frequency"),
            }
            for c in data
        ]
    except Exception as e:
        _log.warning("Fivetran list_connectors live call failed (%s); falling back to demo snapshot.", e)
        return _demo_snapshot()


def get_sync_status(connector_id: str) -> dict[str, Any] | None:
    auth = _auth_header()
    if not auth:
        for c in _demo_snapshot():
            if c["id"] == connector_id:
                return c
        return None
    try:
        url = f"{_FT['base_url']}/connectors/{connector_id}"
        r = requests.get(url, headers={"Authorization": auth}, timeout=10)
        r.raise_for_status()
        return r.json().get("data", {})
    except Exception as e:
        _log.warning("Fivetran get_sync_status failed: %s", e)
        return None
