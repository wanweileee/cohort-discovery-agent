"""FastAPI landing page — the canonical 'Hosted Project URL' for the Devpost submission.

Three endpoints:
  - GET  /              → static landing page
  - POST /demo/trigger  → kicks off a canned cycle and returns the top cohort URL
  - GET  /health        → liveness check
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse

app = FastAPI(title="Cohort Discovery Agent")

_THIS_DIR = Path(__file__).parent


@app.get("/", response_class=HTMLResponse)
def landing() -> HTMLResponse:
    return HTMLResponse(content=(_THIS_DIR / "index.html").read_text(encoding="utf-8"))


@app.post("/demo/trigger")
def trigger_demo() -> JSONResponse:
    from agent.main import run_cycle
    try:
        results = run_cycle(outcome="free_to_paid_14d", mode="demo")
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)
    if not results:
        return JSONResponse({"ok": True, "message": "Cycle ran but no cohorts passed the gate.", "cohorts": []})
    return JSONResponse({
        "ok": True,
        "cohort_count": len(results),
        "top_cohort": {
            "cohort_id": results[0]["cohort_id"],
            "campaign_id": results[0].get("campaign_id"),
            "detail_page_url": results[0].get("detail_page_url"),
            "channel": results[0]["channel_choice"]["primary_channel"],
            "lift": results[0]["stats"]["lift"],
            "n": results[0]["stats"]["n"],
        },
    })


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
