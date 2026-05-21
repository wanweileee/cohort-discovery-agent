"""One-time bootstrap for agent_state.* tables.

Runs the DDL from schema/bigquery_ddl.sql so datasets and tables exist before
the agent first writes to them. Idempotent (CREATE … IF NOT EXISTS).
"""
from __future__ import annotations

from pathlib import Path

from google.cloud import bigquery

from agent.tools.config_loader import load_config

DDL_PATH = Path(__file__).resolve().parents[1] / "schema" / "bigquery_ddl.sql"


def main():
    cfg = load_config()
    client = bigquery.Client(project=cfg["gcp"]["project_id"])
    ddl = DDL_PATH.read_text(encoding="utf-8")
    # Split on `;` to run statements individually. Comments and CREATE SCHEMA lines are fine.
    for stmt in (s.strip() for s in ddl.split(";")):
        if not stmt or stmt.startswith("--"):
            continue
        client.query(stmt).result()
    print("Datasets + tables ensured.")


if __name__ == "__main__":
    main()
