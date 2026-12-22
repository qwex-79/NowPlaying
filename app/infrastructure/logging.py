"""Best-effort application logging to the per-user data directory."""
from __future__ import annotations

import os
import threading
from datetime import datetime

from app.infrastructure.paths import CONFIG_DIR, LOG_PATH

MAX_LOG_BYTES = 1_000_000
_log_lock = threading.Lock()


def _set_aside_full_log() -> None:
    """Keep one previous part, so the log never takes more than about 2 MB."""
    try:
        if LOG_PATH.stat().st_size >= MAX_LOG_BYTES:
            os.replace(LOG_PATH, LOG_PATH.with_name(LOG_PATH.name + ".1"))
    except OSError:
        pass  # there is no log yet, or another program holds it open


def log_message(message: str) -> None:
    """Best-effort UTF-8 log. Logging must never crash the app."""
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
        with _log_lock:
            _set_aside_full_log()
            # A player can cut a title in the middle of an emoji; that must not raise here.
            with LOG_PATH.open("a", encoding="utf-8", errors="replace") as log_file:
                log_file.write(f"[{stamp}] {message}\n")
    except OSError:
        pass


