"""Orchestration loop: generate → query → evaluate → score → channel → draft → route.

Single entrypoint: `run_cycle(outcome, mode)`. Used by:
  - demo.py             (terminal demo)
  - landing/app.py      (/demo/trigger endpoint)
  - any scheduled job   (e.g. nightly Cloud Run job)

The loop is structured so a failure on any single hypothesis (Gemini safety
block, bad SQL, empty cohort) is logged and skipped — the cycle continues.
"""
from __future__ import annotations

import logging
import time

from rich.console import Console

from agent import (
    business_scorer,
    campaign_drafter,
    channel_selector,
    cohort_query_builder,
    hypothesis_generator,
    state_manager,
    statistical_evaluator,
)
from agent import approval_router
from agent.tools import bigquery_tool
from agent.tools.config_loader import load_config
from detail_pages import generator as detail_pages

_log = logging.getLogger(__name__)
_cfg = load_config()
_console = Console()


def run_cycle(outcome: str = "free_to_paid_14d", mode: str = "live", top_n: int = 5) -> list[dict]:
    started_at = time.time()
    cycle_id = state_manager.open_cycle(outcome=outcome, mode=mode)
    _console.rule(f"[bold cyan]Cycle {cycle_id} — outcome={outcome} mode={mode}")

    baseline = bigquery_tool.baseline_outcome_rate("upgraded_within_14d")
    _console.log(f"Baseline outcome rate: [bold]{baseline:.4f}[/bold]")

    _console.log("[cyan]→[/] Generating hypotheses…")
    hypotheses = hypothesis_generator.generate(outcome)
    _console.log(f"  {len(hypotheses)} hypotheses generated")

    candidates: list[dict] = []
    all_hypothesis_results: list[dict] = []
    for i, h in enumerate(hypotheses, 1):
        pattern = h.get("behavioral_pattern", "")
        _console.log(f"[cyan]→[/] [{i}/{len(hypotheses)}] Testing: {pattern[:70]}")

        try:
            cohort_df, sql, source = cohort_query_builder.build_and_execute(h)
        except Exception as e:
            _console.log(f"  [yellow]skipped[/]: query build failed ({e})")
            all_hypothesis_results.append({"pattern": pattern, "passes": False, "reason": "query_failed", "lift": None, "n": 0})
            continue

        if cohort_df is None or len(cohort_df) == 0:
            _console.log("  [yellow]skipped[/]: empty cohort")
            all_hypothesis_results.append({"pattern": pattern, "passes": False, "reason": "empty", "lift": None, "n": 0})
            continue

        stats = statistical_evaluator.evaluate_cohort(cohort_df, baseline)
        result_entry = {
            "pattern": pattern,
            "passes": stats["passes"],
            "reason": stats.get("reason", ""),
            "lift": stats.get("lift"),
            "n": stats["n"],
        }
        all_hypothesis_results.append(result_entry)

        if not stats["passes"]:
            _console.log(f"  ✗ [yellow]reject[/] n={stats['n']} reason={stats.get('reason')}")
            continue

        score = business_scorer.score(stats)
        _console.log(f"  ✓ [green]pass[/] n={stats['n']} lift={stats['lift']:.2f}x p={stats['p_value']:.4f} ARR=${score['projected_arr']:,.0f}")

        cohort_id = state_manager.save_cohort(h["hypothesis_id"], stats, score, sql)
        candidates.append({
            "cohort_id": cohort_id,
            "hypothesis": h,
            "stats": stats,
            "score": score,
            "users": cohort_df,
            "cohort_sql": sql,
            "sql_source": source,
        })

    candidates.sort(key=lambda c: c["score"]["composite_score"], reverse=True)
    top = candidates[:top_n]
    _console.log(f"[bold]{len(candidates)}[/] cohorts passed the gate. Top [bold]{len(top)}[/] selected.")

    for c in top:
        c["channel_choice"] = channel_selector.select(c["users"])
        _console.log(f"  → channel for `{c['hypothesis']['behavioral_pattern'][:50]}`: {c['channel_choice']['primary_channel']}")
        c["campaign"] = campaign_drafter.draft(c, channel=c["channel_choice"]["primary_channel"])

    duration = time.time() - started_at
    cycle_summary = {
        "hypothesis_count": len(hypotheses),
        "passing_cohorts": len(candidates),
        "duration_seconds": duration,
        "all_hypotheses": all_hypothesis_results,
    }

    for c in top:
        page_url = detail_pages.generate_page(c, campaign_id="pending", cycle_summary=cycle_summary)
        campaign_id = approval_router.route(c, detail_page_url=page_url)
        # Regenerate the page with the real campaign_id so the URL inside the page is correct.
        page_url = detail_pages.generate_page(c, campaign_id=campaign_id, cycle_summary=cycle_summary)
        c["campaign_id"] = campaign_id
        c["detail_page_url"] = page_url

    state_manager.close_cycle(
        cycle_id,
        hypothesis_count=len(hypotheses),
        passing_cohorts=len(candidates),
        top_cohort_ids=[c["cohort_id"] for c in top],
    )
    _console.rule(f"[bold green]Cycle complete in {duration:.1f}s — {len(top)} cohorts routed for approval")

    return top


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")
    run_cycle()
