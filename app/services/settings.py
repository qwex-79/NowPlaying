"""Persistent preferences, encrypted credentials and Windows autostart."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from app.infrastructure.paths import CONFIG_DIR, CONFIG_PATH
from app.infrastructure.logging import log_message
from app.services.secret_store import protect_secret, unprotect_secret

BASE_DIR = Path(__file__).resolve().parents[2]
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "NowPlaying"
DEFAULT_CONFIG: dict[str, Any] = {
    "show_when_paused": False,
    "start_with_windows": False,
    "discogs_token": "",
}

def load_config() -> dict[str, Any]:
    # Migrate the previous in-project data folder once, without overwriting newer
    # per-user data. This preserves preferences when upgrading from 2.1.x.
    legacy_dir = BASE_DIR / "app" / "core" / "NowPlayingData"
    if not CONFIG_PATH.exists() and legacy_dir.exists():
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            for filename in ("settings.json", "now_playing.log"):
                source = legacy_dir / filename
                target = CONFIG_DIR / filename
                if source.is_file() and not target.exists():
                    target.write_bytes(source.read_bytes())
        except OSError:
            pass
    config = DEFAULT_CONFIG.copy()
    legacy_settings = False
    try:
        saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            legacy_settings = any(key in saved for key in ("vk_token", "discogs", "placeholder"))
            for key in ("show_when_paused", "start_with_windows"):
                if key in saved:
                    config[key] = saved[key]
            encrypted_token = saved.get("discogs_token_dpapi", "")
            legacy_plain_token = saved.get("discogs_token", "")
            if encrypted_token:
                try:
                    config["discogs_token"] = unprotect_secret(str(encrypted_token))
                except (OSError, ValueError) as error:
                    # Preserve the opaque DPAPI blob so saving unrelated settings
                    # cannot destroy a token that is temporarily unreadable.
                    config["_discogs_token_dpapi_preserve"] = str(encrypted_token)
                    log_message(f"Не удалось расшифровать Discogs token через Windows DPAPI: {error!r}")
            elif isinstance(legacy_plain_token, str):
                # Migrate a token from an earlier development build to DPAPI.
                config["discogs_token"] = legacy_plain_token.strip()
                if config["discogs_token"]:
                    legacy_settings = True
            # The old browser-only filter is intentionally ignored: all active
            # Windows media sessions are now eligible by default.
            if "start_with_windows" not in saved and "autorun" in saved:
                config["start_with_windows"] = bool(saved["autorun"])
    except (OSError, ValueError, TypeError):
        pass

    # Validate types so a damaged settings file cannot break the desktop application.
    for key in ("show_when_paused", "start_with_windows"):
        config[key] = bool(config[key])
    if not isinstance(config.get("discogs_token"), str):
        config["discogs_token"] = ""

    # The old build stored VK/Discogs credentials in plaintext. Replace that file
    # with the new, token-free schema as soon as this version is opened.
    if legacy_settings:
        try:
            save_config(config)
            log_message("Удалены устаревшие поля VK/Discogs из локальных настроек. Выданные ранее токены этим не отзываются.")
        except OSError as error:
            log_message(f"Не удалось очистить старые настройки: {error!r}")
    return config


def save_config(config: dict[str, Any]) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    stored = dict(config)
    token = str(stored.pop("discogs_token", "") or "").strip()
    preserved_ciphertext = str(stored.pop("_discogs_token_dpapi_preserve", "") or "")
    stored.pop("discogs_token_dpapi", None)
    if token:
        stored["discogs_token_dpapi"] = protect_secret(token)
    elif preserved_ciphertext:
        stored["discogs_token_dpapi"] = preserved_ciphertext
    temporary = CONFIG_PATH.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(stored, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, CONFIG_PATH)


def set_autostart(enabled: bool) -> None:
    """Add/remove this script from the current user's Windows Run key."""
    if sys.platform != "win32":
        raise OSError("Автозапуск через реестр доступен только в Windows")

    import winreg

    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER,
        RUN_KEY,
        0,
        winreg.KEY_SET_VALUE,
    ) as key:
        if not enabled:
            try:
                winreg.DeleteValue(key, RUN_VALUE)
            except FileNotFoundError:
                pass
            return

        if getattr(sys, "frozen", False):
            command = f'"{Path(sys.executable).resolve()}" --minimized'
        else:
            executable = Path(sys.executable).resolve()
            pythonw = executable.with_name("pythonw.exe")
            if not pythonw.exists():
                pythonw = executable
            script = BASE_DIR / "main.py"
            command = f'"{pythonw}" "{script}" --minimized'

        winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, command)


