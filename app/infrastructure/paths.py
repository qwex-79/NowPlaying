"""Stable per-user data locations, independent of the installation directory."""
from __future__ import annotations
import os, sys
from pathlib import Path
def user_data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData/Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local/share"))
    return base / "NowPlaying"
DATA_DIR = user_data_dir()
CONFIG_DIR = DATA_DIR
CONFIG_PATH = DATA_DIR / "settings.json"
LOG_PATH = DATA_DIR / "now_playing.log"
COVER_CACHE_PATH = DATA_DIR / "cover_cache.json"
