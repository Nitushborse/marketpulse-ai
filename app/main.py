import asyncio
from contextlib import asynccontextmanager
import logging

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api import companies, pipeline, summaries, ws
from app.core.config import PROJECT_ROOT, settings
from app.database.session import get_db
from app.services.realtime.watcher import background_watcher_loop

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_data_dirs()
    watcher_task = asyncio.create_task(background_watcher_loop())
    logger.info("MarketPulse AI started with real-time watcher active.")
    try:
        yield
    finally:
        watcher_task.cancel()
        try:
            await watcher_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title=settings.APP_NAME,
    description="AI-powered Indian earnings call intelligence platform",
    version="1.0.0",
    docs_url=None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API & WebSocket routers
app.include_router(companies.router)
app.include_router(summaries.router)
app.include_router(pipeline.router)
app.include_router(ws.router)


@app.get("/docs", include_in_schema=False)
async def custom_swagger_ui() -> HTMLResponse:
    html = get_swagger_ui_html(
        openapi_url=app.openapi_url,
        title=f"{app.title} - Swagger UI",
        swagger_ui_parameters={"syntaxHighlight.theme": "obsidian"},
    )
    dark_css = """
    <style>
        html { filter: invert(88%) hue-rotate(180deg); background-color: #111; }
        img, video, .microlight { filter: invert(100%) hue-rotate(180deg); }
    </style>
    """
    return HTMLResponse(html.body.decode("utf-8").replace("</head>", f"{dark_css}</head>"))


@app.get("/api/health", tags=["Health"])
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": settings.APP_NAME}


@app.get("/api/health/database", tags=["Health"])
def database_health(db: Session = Depends(get_db)) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}


# Serve built React frontend in production (single-command mode)
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")


@app.get("/", include_in_schema=False)
def serve_frontend():
    index_file = FRONTEND_DIST / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)
    return {
        "service": settings.APP_NAME,
        "docs": "/docs",
        "websocket": "/ws/summaries",
        "hint": "Run the React dev server or build frontend/dist.",
    }