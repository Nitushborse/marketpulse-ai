import asyncio
from typing import Literal

from fastapi import APIRouter, Query

from app.core.config import settings
from app.schemas.api import PipelineStatusOut
from app.services.realtime.watcher import pipeline_state, run_pipeline_once
from app.services.realtime.ws_manager import ws_manager

router = APIRouter(prefix="/api/pipeline", tags=["Pipeline"])


@router.get("/status", response_model=PipelineStatusOut)
def get_pipeline_status() -> PipelineStatusOut:
    return PipelineStatusOut(
        running=pipeline_state["running"],
        watch_mode=pipeline_state.get("watch_mode", settings.WATCH_MODE),
        max_new_per_cycle=settings.MAX_NEW_PER_CYCLE,
        poll_interval_seconds=settings.POLL_INTERVAL_SECONDS,
        active_ws_clients=ws_manager.active_count,
        last_run_at=pipeline_state["last_run_at"],
        last_result=pipeline_state["last_result"],
        last_error=pipeline_state["last_error"],
    )


@router.post("/trigger")
async def trigger_pipeline(
    lookback_days: int = Query(default=7, ge=1, le=90),
    max_items: int = Query(default=5, ge=1, le=20),
    mode: Literal["watchlist", "all"] = Query(default="watchlist"),
) -> dict:
    if pipeline_state["running"]:
        return {
            "status": "already_running",
            "message": "Pipeline scan is already running.",
        }

    asyncio.create_task(
        run_pipeline_once(
            lookback_days=lookback_days,
            max_items=max_items,
            mode=mode,
        )
    )
    return {
        "status": "started",
        "mode": mode,
        "lookback_days": lookback_days,
        "max_items": max_items,
        "message": "Pipeline scan started in background. New summaries will stream via /ws/summaries.",
    }