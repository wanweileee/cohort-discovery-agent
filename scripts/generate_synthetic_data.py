"""Seed BigQuery with ~5000 fake VideoForge users so the agent has something to find.

The patterns the agent should discover (from BUILD_SPEC.md §1.3):
  1. high-export early users (first-session ≥3 exports)        → 4x lift
  2. stalled inviters (invites sent, none accepted)             → 7x lift if re-engaged
  3. brand-asset importers in first 24h                         → 5x lift
  4. soft-limit hitters                                         → 3x lift in 7d
  5. random noise (~60% unremarkable)                           → keeps signal-finding non-trivial

These patterns are blended into a single users table; an event stream is
generated to back them up. Outcome labels (`upgraded_within_14d`) are
written into `raw.events` + populated by `build_marts.py` into `marts.*`.

Idempotent: writes via `WRITE_TRUNCATE`. Safe to re-run.
"""
from __future__ import annotations

import json
import random
import uuid
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
from faker import Faker

from google.cloud import bigquery

from agent.tools.config_loader import load_config

fake = Faker()
Faker.seed(42)
random.seed(42)
np.random.seed(42)

CFG = load_config()
PROJECT = CFG["gcp"]["project_id"]
RAW = CFG["gcp"]["bigquery_dataset_raw"]

N_USERS = 5000
TODAY = datetime(2026, 5, 22, tzinfo=timezone.utc)  # matches BUILD_SPEC currentDate
HISTORY_DAYS = 90  # signup window
BASELINE_UPGRADE_RATE = CFG["baseline"]["free_to_paid_14d"]

PLAN_TIERS = ["free", "pro", "business", "enterprise"]
PLAN_WEIGHTS = [0.80, 0.13, 0.05, 0.02]  # free-heavy, like a real PLG funnel


@dataclass
class UserRecord:
    user_id: str
    email: str
    signup_date: str
    plan_tier: str
    first_paid_date: str | None
    current_mrr: float
    pattern: str  # which seeded pattern (for documentation, not used by agent)
    upgraded_within_14d: bool


def pick_pattern() -> str:
    """Decide which behavioral bucket a user falls into."""
    r = random.random()
    if r < 0.08:
        return "high_export_early"      # ~400 users
    if r < 0.14:
        return "stalled_inviter"        # ~300 users
    if r < 0.20:
        return "brand_asset_importer"   # ~300 users
    if r < 0.26:
        return "soft_limit_hitter"      # ~300 users
    return "noise"                       # ~3700 users


def signup_date_for(_pattern: str) -> datetime:
    days_ago = random.randint(14, HISTORY_DAYS)
    return TODAY - timedelta(days=days_ago)


def upgrade_probability(pattern: str) -> float:
    """Outcome rate by pattern. Lifts are slightly higher than 'detection threshold'
    so the seeded signals reliably pass the z-test (n≥200, lift≥1.5, p<0.01)."""
    base = BASELINE_UPGRADE_RATE
    return {
        "high_export_early": base * 5.5,
        "stalled_inviter": base * 4.5,
        "brand_asset_importer": base * 5.0,
        "soft_limit_hitter": base * 3.0,
        "noise": base * 0.85,  # the unremarkable majority pulls baseline ~0.04
    }[pattern]


def generate_users() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Build users + customers + subscriptions + invoices + contacts + emails frames."""
    users: list[dict] = []
    customers: list[dict] = []
    subs: list[dict] = []
    invoices: list[dict] = []
    contacts: list[dict] = []
    emails: list[dict] = []

    for _ in range(N_USERS):
        uid = f"u_{uuid.uuid4().hex[:12]}"
        pattern = pick_pattern()
        signup = signup_date_for(pattern)

        plan = np.random.choice(PLAN_TIERS, p=PLAN_WEIGHTS)
        upgraded = random.random() < upgrade_probability(pattern)
        first_paid = (signup + timedelta(days=random.randint(1, 14))) if upgraded and plan != "free" else None
        if upgraded and plan == "free":
            # Treat 'upgraded' as: free user converted to pro within 14d. Reflect by setting plan.
            plan = random.choice(["pro", "business"])
            first_paid = signup + timedelta(days=random.randint(1, 14))
        mrr = {"free": 0, "pro": 29, "business": 99, "enterprise": 499}[plan]

        email = fake.email()
        users.append(
            asdict(
                UserRecord(
                    user_id=uid,
                    email=email,
                    signup_date=signup.date().isoformat(),
                    plan_tier=plan,
                    first_paid_date=first_paid.date().isoformat() if first_paid else None,
                    current_mrr=mrr,
                    pattern=pattern,
                    upgraded_within_14d=upgraded,
                )
            )
        )

        customers.append({
            "customer_id": f"cus_{uid}",
            "email": email,
            "created_at": signup.isoformat(),
            "metadata": json.dumps({"plan": plan}),
        })

        if plan != "free":
            subs.append({
                "subscription_id": f"sub_{uid}",
                "customer_id": f"cus_{uid}",
                "plan": plan,
                "status": "active",
                "current_period_start": (first_paid or signup).isoformat(),
                "current_period_end": ((first_paid or signup) + timedelta(days=30)).isoformat(),
                "created_at": (first_paid or signup).isoformat(),
            })
            invoices.append({
                "invoice_id": f"in_{uid}",
                "customer_id": f"cus_{uid}",
                "amount_paid": mrr,
                "status": "paid",
                "created_at": (first_paid or signup).isoformat(),
            })

        first_name = fake.first_name()
        last_name = fake.last_name()
        contacts.append({
            "contact_id": f"c_{uid}",
            "email": email,
            "first_name": first_name,
            "last_name": last_name,
            "company": fake.company(),
            "created_at": signup.isoformat(),
        })

        # Email sends — between 1 and 6 in the last 30 days
        n_emails = random.randint(1, 6)
        for i in range(n_emails):
            sent_at = TODAY - timedelta(days=random.randint(1, 30))
            opened = random.random() < (0.55 if pattern != "noise" else 0.32)
            clicked = opened and random.random() < 0.3
            emails.append({
                "message_id": f"msg_{uid}_{i}",
                "contact_id": f"c_{uid}",
                "sent_at": sent_at.isoformat(),
                "opened_at": (sent_at + timedelta(hours=random.randint(1, 48))).isoformat() if opened else None,
                "clicked_at": (sent_at + timedelta(hours=random.randint(2, 72))).isoformat() if clicked else None,
                "campaign": random.choice(["onboarding", "weekly_tips", "feature_announce"]),
            })

    return (
        pd.DataFrame(users),
        pd.DataFrame(customers),
        pd.DataFrame(subs),
        pd.DataFrame(invoices),
        pd.DataFrame(contacts),
        pd.DataFrame(emails),
    )


def generate_events(users_df: pd.DataFrame) -> pd.DataFrame:
    """For each user, fan out 5–40 product events depending on pattern."""
    rows = []
    for _, u in users_df.iterrows():
        pattern = u["pattern"]
        signup = datetime.fromisoformat(u["signup_date"])
        signup = signup.replace(tzinfo=timezone.utc)
        n_events = {
            "high_export_early": random.randint(15, 40),
            "stalled_inviter": random.randint(8, 20),
            "brand_asset_importer": random.randint(10, 30),
            "soft_limit_hitter": random.randint(20, 35),
            "noise": random.randint(3, 12),
        }[pattern]

        first_session_id = f"s_{u['user_id']}_0"

        # Pattern-specific first-session salting:
        if pattern == "high_export_early":
            for k in range(random.randint(3, 6)):
                rows.append({
                    "user_id": u["user_id"],
                    "event_timestamp": (signup + timedelta(minutes=random.randint(2, 50))).isoformat(),
                    "event_name": "export_completed",
                    "event_properties": json.dumps({"format": random.choice(["mp4", "mov", "gif"])}),
                    "session_id": first_session_id,
                })

        if pattern == "brand_asset_importer":
            for k in range(random.randint(1, 4)):
                rows.append({
                    "user_id": u["user_id"],
                    "event_timestamp": (signup + timedelta(hours=random.randint(0, 23))).isoformat(),
                    "event_name": "brand_asset_imported",
                    "event_properties": json.dumps({"asset_type": random.choice(["logo", "font", "color_palette"])}),
                    "session_id": first_session_id,
                })

        if pattern == "stalled_inviter":
            for k in range(random.randint(1, 3)):
                rows.append({
                    "user_id": u["user_id"],
                    "event_timestamp": (signup + timedelta(days=random.randint(0, 5))).isoformat(),
                    "event_name": "team_invite_sent",
                    "event_properties": json.dumps({"invited_email": fake.email()}),
                    "session_id": f"s_{u['user_id']}_inv",
                })
            # No invite_accepted events for this pattern — that's the point.

        if pattern == "soft_limit_hitter":
            for k in range(random.randint(1, 3)):
                rows.append({
                    "user_id": u["user_id"],
                    "event_timestamp": (signup + timedelta(days=random.randint(2, 14))).isoformat(),
                    "event_name": "soft_limit_hit",
                    "event_properties": json.dumps({"limit_type": random.choice(["export_minutes", "team_seats", "storage_gb"])}),
                    "session_id": f"s_{u['user_id']}_lim",
                })

        # Filler / background events
        for _ in range(n_events):
            ts = signup + timedelta(days=random.randint(0, max(1, (TODAY - signup).days)))
            rows.append({
                "user_id": u["user_id"],
                "event_timestamp": ts.isoformat(),
                "event_name": random.choice(
                    ["app_open", "template_browsed", "edit_started", "project_saved", "video_uploaded"]
                ),
                "event_properties": json.dumps({}),
                "session_id": f"s_{u['user_id']}_{random.randint(1, 8)}",
            })

    return pd.DataFrame(rows)


def write_table(df: pd.DataFrame, dataset: str, table: str, schema: list[bigquery.SchemaField] | None = None):
    client = bigquery.Client(project=PROJECT)
    table_id = f"{PROJECT}.{dataset}.{table}"
    job_config = bigquery.LoadJobConfig(
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        schema=schema,
    )
    # Drop the non-schema 'pattern' helper column before upload
    upload_df = df.drop(columns=[c for c in ["pattern", "upgraded_within_14d"] if c in df.columns]) if table != "users_seed" else df
    job = client.load_table_from_dataframe(upload_df, table_id, job_config=job_config)
    job.result()
    print(f"  loaded {len(df):>6,} rows → {table_id}")


def main():
    print("Generating synthetic users…")
    users, customers, subs, invoices, contacts, emails = generate_users()
    print(f"  generated {len(users):,} users")

    print("Generating event stream…")
    events = generate_events(users)
    print(f"  generated {len(events):,} events")

    # Persist a seed copy of users with the `pattern` column (for build_marts to read outcome).
    print("Writing to BigQuery…")
    client = bigquery.Client(project=PROJECT)

    # users_seed (keeps `pattern` + outcome) — internal, lives in raw
    seed_table_id = f"{PROJECT}.{RAW}.users_seed"
    client.load_table_from_dataframe(
        users,
        seed_table_id,
        job_config=bigquery.LoadJobConfig(write_disposition="WRITE_TRUNCATE"),
    ).result()
    print(f"  loaded {len(users):,} rows → {seed_table_id}")

    write_table(customers, RAW, "stripe_customers")
    write_table(subs, RAW, "stripe_subscriptions")
    write_table(invoices, RAW, "stripe_invoices")
    write_table(contacts, RAW, "hubspot_contacts")
    write_table(emails, RAW, "hubspot_emails")
    write_table(events, RAW, "events")

    print("\nDone. Now run: python scripts/build_marts.py")


if __name__ == "__main__":
    main()
