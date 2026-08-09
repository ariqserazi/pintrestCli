import importlib.util
import shutil
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import text

from app.config import PROJECT_ROOT, get_settings
from app.database import SessionLocal, init_db
from app.ollama_client import ollama_health


async def diagnose() -> dict[str, Any]:
    settings = get_settings()
    checks: dict[str, dict[str, Any]] = {}

    try:
        init_db()
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        checks["database"] = {"ok": True, "url": settings.database_url}
    except Exception as exc:
        checks["database"] = {"ok": False, "error": str(exc)}

    for executable in ("yt-dlp", "ffmpeg"):
        path = shutil.which(executable)
        checks[executable] = {"ok": bool(path), "path": path}

    try:
        mcp_available = importlib.util.find_spec("mcp.server.fastmcp") is not None
    except (ImportError, ModuleNotFoundError):
        mcp_available = False
    checks["mcp_sdk"] = {
        "ok": mcp_available,
        "python": sys.executable,
        "fix": None if mcp_available else "Install the project with `python -m pip install -e '.[hermes]'`.",
    }
    checks["ollama"] = await ollama_health()

    download_root = settings.download_root_path
    try:
        download_root.mkdir(parents=True, exist_ok=True)
        checks["download_root"] = {"ok": True, "path": str(download_root)}
    except OSError as exc:
        checks["download_root"] = {"ok": False, "path": str(download_root), "error": str(exc)}

    required_ok = all(
        bool(checks[name].get("ok") or checks[name].get("available"))
        for name in ("database", "yt-dlp", "ffmpeg", "mcp_sdk", "ollama", "download_root")
    )
    return {
        "ok": required_ok,
        "project_root": str(PROJECT_ROOT),
        "python": sys.executable,
        "config_file": str(Path(PROJECT_ROOT) / ".env"),
        "checks": checks,
    }
