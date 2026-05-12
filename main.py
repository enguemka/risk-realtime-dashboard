"""
Afriland First Bank — Real-Time Risk Dashboard
FastAPI backend
"""

import asyncio
import os
from collections import deque
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import synthetic

app = FastAPI(title="Afriland Risk Dashboard")

# ── In-memory rolling history (maxlen=60 per KPI) ────────────────────────────
KPI_IDS = ["kpi1", "kpi2", "kpi3", "kpi4", "kpi5"]
history: dict[str, deque] = {k: deque(maxlen=60) for k in KPI_IDS}

# Latest snapshot
latest_snapshot: Optional[dict] = None


def _store_snapshot(snapshot: dict):
    """Persist snapshot values into per-KPI history deques."""
    global latest_snapshot
    latest_snapshot = snapshot
    ts = snapshot["timestamp"]
    for kpi_id in KPI_IDS:
        kpi = snapshot["kpis"][kpi_id]
        history[kpi_id].append({"timestamp": ts, "value": kpi["value"]})


async def _background_loop():
    """Fires every 30 seconds, advances synthetic engine, stores snapshot."""
    while True:
        try:
            snap = synthetic.tick()
            _store_snapshot(snap)
        except Exception as exc:
            print(f"[background_loop] error: {exc}")
        await asyncio.sleep(30)


@app.on_event("startup")
async def startup_event():
    # Seed initial data — run 5 ticks so history isn't empty on first load
    for _ in range(5):
        snap = synthetic.tick()
        _store_snapshot(snap)
    asyncio.create_task(_background_loop())


# ── Static files ──────────────────────────────────────────────────────────────
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
async def root():
    return FileResponse("static/index.html")


# ── API endpoints ─────────────────────────────────────────────────────────────
@app.get("/api/metrics")
async def get_metrics(force_stress: Optional[str] = Query(None)):
    """
    Returns the latest snapshot of all 5 KPIs.
    Optional ?force_stress=<type> triggers a stress scenario immediately.
    Valid types: npl_spike, liquidity_crunch, rate_shock, capital_erosion, revenue_shock
    """
    if force_stress:
        try:
            synthetic.force_stress(force_stress)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        # Run a fresh tick so the forced stress is immediately reflected
        snap = synthetic.tick()
        _store_snapshot(snap)

    if latest_snapshot is None:
        raise HTTPException(status_code=503, detail="No data yet")

    return JSONResponse(content=latest_snapshot)


@app.get("/api/history/{kpi_id}")
async def get_history(kpi_id: str):
    """
    Returns last 60 data points for a KPI as [{timestamp, value}, ...].
    """
    if kpi_id not in KPI_IDS:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown KPI '{kpi_id}'. Valid IDs: {KPI_IDS}",
        )
    return JSONResponse(content=list(history[kpi_id]))
