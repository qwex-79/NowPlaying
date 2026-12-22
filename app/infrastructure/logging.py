"""Best-effort application logging to the per-user data directory."""
from __future__ import annotations

from datetime import datetime

from app.infrastructure.paths import CONFIG_DIR, LOG_PATH

def log_message(message: str) -> None:
    """Best-effort UTF-8 log. Logging must never crash the app."""
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
        with LOG_PATH.open("a", encoding="utf-8") as log_file:
            log_file.write(f"[{stamp}] {message}\n")
    except OSError:
        pass


