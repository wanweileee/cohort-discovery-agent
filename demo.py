"""Single command for the 3-minute live demo.

Flow:
  1. Architecture banner
  2. Fivetran MCP → list connected sources (real if creds present, else demo snapshot)
  3. Run agent.main.run_cycle() with rich streaming logs
  4. Print top cohorts + detail page URLs
  5. Print 'awaiting Slack approval' hint

Run: python demo.py
"""
from __future__ import annotations

import logging
import time

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from agent.main import run_cycle
from agent.tools import fivetran_tool

logging.basicConfig(level=logging.WARNING, format="%(asctime)s [%(name)s] %(message)s")

console = Console()


def banner():
    console.print(Panel.fit(
        "[bold cyan]Cohort Discovery Agent[/]\n"
        "Gemini 3 + BigQuery + Fivetran + Slack",
        border_style="cyan",
    ))


def show_fivetran_status():
    console.rule("[bold]Fivetran sources")
    connectors = fivetran_tool.list_connectors()
    t = Table(show_header=True, header_style="bold")
    t.add_column("service")
    t.add_column("schema")
    t.add_column("status")
    t.add_column("last sync")
    for c in connectors:
        t.add_row(
            str(c.get("service", "")),
            str(c.get("schema", "")),
            str(c.get("status", "")),
            str(c.get("succeeded_at", "")),
        )
    console.print(t)


def show_top_cohorts(results: list[dict]):
    if not results:
        console.print("[yellow]No cohorts passed the gate this cycle.[/]")
        return
    console.rule("[bold]Top cohorts routed for approval")
    t = Table(show_header=True, header_style="bold")
    t.add_column("Pattern")
    t.add_column("n", justify="right")
    t.add_column("Lift", justify="right")
    t.add_column("p-value", justify="right")
    t.add_column("Channel")
    t.add_column("Detail page")
    for c in results:
        t.add_row(
            c["hypothesis"].get("behavioral_pattern", "")[:60],
            str(c["stats"]["n"]),
            f"{c['stats']['lift']:.2f}x",
            f"{c['stats']['p_value']:.4f}",
            c["channel_choice"]["primary_channel"],
            c.get("detail_page_url", "—"),
        )
    console.print(t)
    console.print("\n[dim]Open Slack → channel #cohort-discoveries to approve. Or click the detail page URL above.[/]")


def main():
    banner()
    show_fivetran_status()
    time.sleep(0.6)  # gives the operator a beat to read it on stage
    console.rule("[bold]Running discovery cycle")
    results = run_cycle(outcome="free_to_paid_14d", mode="demo")
    show_top_cohorts(results)


if __name__ == "__main__":
    main()
