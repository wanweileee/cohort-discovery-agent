"""Shared helpers for mock destination clients."""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

LOGS_DIR = Path(__file__).resolve().parents[3] / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)

_log = logging.getLogger(__name__)


def write_log(tool: str, payload: dict) -> str:
    """Append the payload to logs/{tool}.jsonl, return the fake API id."""
    fake_id = f"{tool}_{uuid.uuid4().hex[:12]}"
    record = {
        "id": fake_id,
        "tool": tool,
        "sent_at": datetime.now(timezone.utc).isoformat(),
        "payload": payload,
    }
    log_path = LOGS_DIR / f"{tool}.jsonl"
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    _log.info("[mock:%s] logged %s → %s", tool, fake_id, log_path)
    return fake_id
