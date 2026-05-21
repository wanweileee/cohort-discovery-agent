"""BigQuery access with guard rails for LLM-generated SQL.

`validate_select_only()` is the single point that decides whether a query
from the cohort_query_builder is safe to execute. Adding new safety rules
goes here, not scattered through the agent.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

import pandas as pd
from google.cloud import bigquery

from agent.tools.config_loader import load_config

_log = logging.getLogger(__name__)
_cfg = load_config()
_PROJECT = _cfg["gcp"]["project_id"]
_MARTS = _cfg["gcp"]["bigquery_dataset_marts"]
_STATE = _cfg["gcp"]["bigquery_dataset_state"]

_client = bigquery.Client(project=_PROJECT)

# Allowlist: agent may only read marts.*. Everything else (raw.*, agent_state.*) is off-limits
# to LLM-generated SQL — it must go through dedicated functions in this file.
_ALLOWED_TABLE_PATTERN = re.compile(rf"`?{re.escape(_PROJECT)}\.{re.escape(_MARTS)}\.[a-z_0-9]+`?", re.IGNORECASE)
_FORBIDDEN_KEYWORDS = re.compile(r"\b(INSERT|UPDATE|DELETE|DROP|MERGE|TRUNCATE|ALTER|CREATE)\b", re.IGNORECASE)
_MAX_BYTES_SCANNED = 1 * 1024 * 1024 * 1024  # 1 GB


@dataclass
class ValidationResult:
    ok: bool
    reason: str = ""
    bytes_to_scan: int = 0


def validate_select_only(sql: str) -> ValidationResult:
    """Reject anything that mutates, ranges outside marts.*, or scans too much."""
    if not sql or not sql.strip():
        return ValidationResult(False, "empty_sql")
    if _FORBIDDEN_KEYWORDS.search(sql):
        return ValidationResult(False, "non_select_keyword_present")
    if not re.match(r"\s*(WITH|SELECT)\b", sql.strip(), re.IGNORECASE):
        return ValidationResult(False, "must_start_with_select_or_with")

    # Every fully-qualified reference must be under marts.*
    qualified_refs = re.findall(r"`[^`]+`|\b\w+\.\w+\.\w+\b", sql)
    for ref in qualified_refs:
        if not _ALLOWED_TABLE_PATTERN.fullmatch(ref):
            return ValidationResult(False, f"forbidden_table_reference:{ref}")

    if "outcome" not in sql.lower() and "upgraded_within_14d" not in sql.lower():
        # The evaluator needs an outcome label; reject queries missing one.
        return ValidationResult(False, "missing_outcome_column")

    # Dry run to estimate bytes
    try:
        job = _client.query(sql, job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False))
        if job.total_bytes_processed and job.total_bytes_processed > _MAX_BYTES_SCANNED:
            return ValidationResult(False, "scans_too_much", bytes_to_scan=job.total_bytes_processed)
        return ValidationResult(True, bytes_to_scan=job.total_bytes_processed or 0)
    except Exception as e:
        return ValidationResult(False, f"dry_run_failed:{e}")


def execute_query(sql: str) -> pd.DataFrame:
    """Run a (already validated) query and return a dataframe."""
    return _client.query(sql).result().to_dataframe()


def baseline_outcome_rate(outcome_name: str = "upgraded_within_14d") -> float:
    """Return the global baseline rate from marts.user_360."""
    sql = f"""
    SELECT AVG(IF({outcome_name}, 1, 0)) AS rate
    FROM `{_PROJECT}.{_MARTS}.user_360`
    WHERE DATE_DIFF(CURRENT_DATE(), signup_date, DAY) >= 14
    """
    df = _client.query(sql).result().to_dataframe()
    return float(df.iloc[0]["rate"])


def get_schema_summary() -> str:
    """Human-readable schema string for prompts. Cached at module load is not worth it —
    schema rarely changes mid-process and BigQuery is fast for INFORMATION_SCHEMA."""
    sql = f"""
    SELECT table_name, column_name, data_type
    FROM `{_PROJECT}.{_MARTS}.INFORMATION_SCHEMA.COLUMNS`
    ORDER BY table_name, ordinal_position
    """
    df = _client.query(sql).result().to_dataframe()
    out = []
    current = None
    for _, row in df.iterrows():
        if row["table_name"] != current:
            current = row["table_name"]
            out.append(f"\nTable `{_PROJECT}.{_MARTS}.{current}`:")
        out.append(f"  - {row['column_name']} ({row['data_type']})")
    return "\n".join(out)


def insert_row(dataset: str, table: str, row: dict) -> None:
    """Append a single row to agent_state.* tables. Errors are logged, not raised
    — agent should keep running even if state persistence has a transient issue."""
    table_id = f"{_PROJECT}.{dataset}.{table}"
    errors = _client.insert_rows_json(table_id, [row])
    if errors:
        _log.warning("insert_rows_json errors for %s: %s", table_id, errors)


def query_to_dataframe(sql: str) -> pd.DataFrame:
    """Trusted internal queries (not from LLM). Skips validation."""
    return _client.query(sql).result().to_dataframe()
