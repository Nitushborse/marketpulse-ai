from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.services.realtime.watcher import pipeline_state
from app.services.realtime.ws_manager import ws_manager

router = APIRouter(tags=["WebSocket"])


@router.websocket("/ws/summaries")
async def summaries_websocket(websocket: WebSocket) -> None:
    """
    Real-time WebSocket stream for downstream services and the React UI.
    Events:
      - connected: initial handshake + current watcher state
      - pipeline_status: watcher started / finished
      - new_summary: full structured summary payload the moment it is produced
    """
    await ws_manager.connect(websocket)
    await websocket.send_json({
        "event": "connected",
        "data": {
            "active_clients": ws_manager.active_count,
            "pipeline_running": pipeline_state["running"],
            "last_run_at": pipeline_state["last_run_at"],
        },
    })

    try:
        while True:
            msg = await websocket.receive_text()
            if msg.strip().lower() == "ping":
                await websocket.send_json({"event": "pong"})
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)