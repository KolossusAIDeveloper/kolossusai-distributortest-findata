"""
Analyst Admin Web Interface — FastAPI + HTMX.

Secured with HTTP Basic Auth (replace with proper auth before any public use).
Usable on a phone browser.

Routes:
    GET  /admin/              — today's dashboard (candidates, watchlist, locked tips)
    POST /admin/approve/{sym} — approve a candidate
    POST /admin/reject/{sym}  — reject a candidate
    POST /admin/publish       — publish Stage 1 watchlist
    POST /admin/cancel/{sym}  — Emergency Cancel single tip
    POST /admin/cancel_day    — Day-level kill switch
    GET  /admin/scorecard     — read-only scorecard view
    GET  /admin/audit         — recent audit log entries
"""

from __future__ import annotations

import os
import secrets
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Any, Dict, Optional

from fastapi import Depends, FastAPI, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates

from findata.storage import FileStore
from findata.publisher.stage1 import Stage1Publisher
from findata.publisher.stage2 import Stage2Publisher

# ── App setup ──────────────────────────────────────────────────────────────

TEMPLATES_DIR = Path(__file__).parent / "templates"

app = FastAPI(title="FinData Analyst Admin", docs_url=None, redoc_url=None)
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
security = HTTPBasic()

store = FileStore(
    base_dir=os.environ.get("FINDATA_DATA_DIR", "data"),
    state_dir=os.environ.get("FINDATA_STATE_DIR", "state"),
    audit_log=os.environ.get("FINDATA_AUDIT_LOG", "logs/audit.jsonl"),
)
stage1 = Stage1Publisher(store)
stage2 = Stage2Publisher(store)

ADMIN_USER = os.environ.get("ADMIN_USER", "analyst")
ADMIN_PASS = os.environ.get("ADMIN_PASS", "changeme")


def _auth(credentials: Annotated[HTTPBasicCredentials, Depends(security)]) -> str:
    ok_user = secrets.compare_digest(credentials.username.encode(), ADMIN_USER.encode())
    ok_pass = secrets.compare_digest(credentials.password.encode(), ADMIN_PASS.encode())
    if not (ok_user and ok_pass):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username


def _today() -> date:
    return date.today()


# ── Routes ─────────────────────────────────────────────────────────────────

@app.get("/admin/", response_class=HTMLResponse)
async def dashboard(request: Request, analyst: str = Depends(_auth)):
    td = _today()
    s1_status = stage1.get_status(td)
    state = store.read_state(td)
    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "analyst": analyst,
            "trade_date": td.isoformat(),
            "s1_status": s1_status,
            "locked_tips": state.get("locked_tips", []),
            "stage2_status": state.get("stage2_status", "pending"),
            "kill_switch": state.get("day_kill_switch", False),
            "now": datetime.utcnow().strftime("%H:%M:%S UTC"),
        },
    )


@app.post("/admin/approve/{symbol}", response_class=HTMLResponse)
async def approve(
    request: Request,
    symbol: str,
    notes: str = Form(default=""),
    analyst: str = Depends(_auth),
):
    td = _today()
    stage1.approve_stock(td, symbol, analyst, notes)
    s1_status = stage1.get_status(td)
    return templates.TemplateResponse(
        "partials/candidates.html",
        {"request": request, "s1_status": s1_status, "analyst": analyst, "trade_date": td.isoformat()},
    )


@app.post("/admin/reject/{symbol}", response_class=HTMLResponse)
async def reject(
    request: Request,
    symbol: str,
    reason: str = Form(default=""),
    analyst: str = Depends(_auth),
):
    td = _today()
    stage1.reject_stock(td, symbol, analyst, reason)
    s1_status = stage1.get_status(td)
    return templates.TemplateResponse(
        "partials/candidates.html",
        {"request": request, "s1_status": s1_status, "analyst": analyst, "trade_date": td.isoformat()},
    )


@app.post("/admin/publish", response_class=HTMLResponse)
async def publish_watchlist(request: Request, analyst: str = Depends(_auth)):
    td = _today()
    result = stage1.publish_watchlist(td, analyst)
    s1_status = stage1.get_status(td)
    return templates.TemplateResponse(
        "partials/watchlist_status.html",
        {"request": request, "result": result, "s1_status": s1_status, "trade_date": td.isoformat()},
    )


@app.post("/admin/cancel/{symbol}", response_class=HTMLResponse)
async def cancel_tip(
    request: Request,
    symbol: str,
    reason: str = Form(default=""),
    analyst: str = Depends(_auth),
):
    td = _today()
    result = stage2.emergency_cancel_tip(td, symbol, analyst, reason)
    state = store.read_state(td)
    return templates.TemplateResponse(
        "partials/locked_tips.html",
        {
            "request": request,
            "locked_tips": state.get("locked_tips", []),
            "cancel_result": result,
            "trade_date": td.isoformat(),
        },
    )


@app.post("/admin/cancel_day", response_class=HTMLResponse)
async def cancel_day(
    request: Request,
    reason: str = Form(default=""),
    analyst: str = Depends(_auth),
):
    td = _today()
    result = stage2.emergency_cancel_day(td, analyst, reason)
    state = store.read_state(td)
    return templates.TemplateResponse(
        "partials/locked_tips.html",
        {
            "request": request,
            "locked_tips": state.get("locked_tips", []),
            "cancel_result": result,
            "day_cancelled": True,
            "trade_date": td.isoformat(),
        },
    )


@app.get("/admin/scorecard", response_class=HTMLResponse)
async def scorecard(request: Request, analyst: str = Depends(_auth)):
    td = _today()
    from datetime import timedelta
    tips_history = []
    for i in range(30):
        d = td - timedelta(days=i)
        s = store.read_state(d)
        for tip in s.get("locked_tips", []):
            tips_history.append({**tip, "trade_date": d.isoformat()})

    total = len(tips_history)
    wins = sum(1 for t in tips_history if t.get("status") == "Target1Hit")
    losses = sum(1 for t in tips_history if t.get("status") == "SLHit")
    win_rate = round(wins / total * 100, 1) if total else 0

    return templates.TemplateResponse(
        "scorecard.html",
        {
            "request": request,
            "analyst": analyst,
            "tips": tips_history,
            "total": total,
            "wins": wins,
            "losses": losses,
            "win_rate": win_rate,
            "trade_date": td.isoformat(),
        },
    )


@app.get("/admin/audit", response_class=HTMLResponse)
async def audit_log(request: Request, analyst: str = Depends(_auth)):
    records = store.read_audit_log()[-50:][::-1]  # last 50, newest first
    verify = store.verify_audit_log()
    return templates.TemplateResponse(
        "audit.html",
        {
            "request": request,
            "records": records,
            "verify": verify,
            "analyst": analyst,
        },
    )


# ── JSON API endpoints (for Telegram bot / mobile) ─────────────────────────

@app.get("/admin/api/status")
async def api_status(analyst: str = Depends(_auth)):
    td = _today()
    state = store.read_state(td)
    s1 = stage1.get_status(td)
    return {
        "trade_date": td.isoformat(),
        "stage1_status": s1["status"],
        "stage2_status": state.get("stage2_status", "pending"),
        "kill_switch": state.get("day_kill_switch", False),
        "candidates_count": len(s1["candidates"]),
        "watchlist_count": len(s1["watchlist"]),
        "locked_tips_count": len(state.get("locked_tips", [])),
    }
