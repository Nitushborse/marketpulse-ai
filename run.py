import logging
import socket
import subprocess
import sys
import time
from pathlib import Path

import uvicorn

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | launcher | %(message)s",
)
logger = logging.getLogger("launcher")

ROOT_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = ROOT_DIR / "frontend"
FRONTEND_DIST = FRONTEND_DIR / "dist" / "index.html"


def is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1.0)
        return sock.connect_ex((host, port)) == 0


def ensure_postgres() -> None:
    if is_port_open("127.0.0.1", 5432):
        logger.info("PostgreSQL is already running on port 5432.")
        return

    compose_file = ROOT_DIR / "docker-compose.yml"
    if not compose_file.exists():
        logger.warning("docker-compose.yml not found; assuming external PostgreSQL.")
        return

    logger.info("Starting PostgreSQL container via docker compose...")
    subprocess.run(["docker", "compose", "up", "-d"], cwd=ROOT_DIR, check=True)

    for _ in range(20):
        if is_port_open("127.0.0.1", 5432):
            logger.info("PostgreSQL is ready.")
            return
        time.sleep(1)

    raise RuntimeError("PostgreSQL did not become ready on port 5432 within 20 seconds.")

def run_migrations() -> None:
    logger.info("Applying Alembic database migrations...")
    subprocess.run(["uv", "run", "alembic", "upgrade", "head"], cwd=ROOT_DIR, check=True)

def ensure_frontend_built() -> None:
    if FRONTEND_DIST.is_file():
        logger.info("Frontend build found at frontend/dist.")
        return

    package_json = FRONTEND_DIR / "package.json"
    if not package_json.exists():
        logger.warning("frontend/package.json not found; skipping UI build.")
        return

    if not (FRONTEND_DIR / "node_modules").exists():
        logger.info("Installing frontend dependencies...")
        subprocess.run(["npm", "install"], cwd=FRONTEND_DIR, check=True)

    logger.info("Building React frontend (frontend/dist)...")
    subprocess.run(["npm", "run", "build"], cwd=FRONTEND_DIR, check=True)


def run_initial_db_sync() -> None:
    from app.services.common.db_sync import sync_all_local_summaries_to_db

    stats = sync_all_local_summaries_to_db()
    logger.info("Startup DB sync complete: %s", stats)


def main() -> None:
    ensure_postgres()
    run_migrations()
    ensure_frontend_built()
    run_initial_db_sync()

    logger.info("Starting MarketPulse AI (Watcher + REST API + WebSocket + UI) on http://127.0.0.1:8000")
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logger.info("MarketPulse AI stopped.")
        sys.exit(0)