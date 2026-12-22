"""Cover lookup orchestration, strict matching and persistent cache management."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

import requests

from app.infrastructure.paths import COVER_CACHE_PATH
from app.infrastructure.logging import log_message
from .common import COVER_CACHE, clean_track_title
from .cover_matching import _artist_matches, _normalize_match_text, _title_matches
from .cover_providers import (
    _discogs_cover, _itunes_cover, _musicbrainz_cover,
    _yandex_cover_url, _yandex_music_cover,
)

CACHE_TTL_SECONDS = 180 * 24 * 60 * 60
PROVIDER_FAILURE_COOLDOWN_SECONDS = 300.0
_cache_lock = threading.RLock()
_cache_loaded = False
_provider_cooldowns: dict[str, float] = {}
_provider_cooldown_lock = threading.Lock()


def _cover_cache_key(artist: str, title: str, album_title: str = "") -> tuple[str, str, str]:
    return (
        _normalize_match_text(artist),
        _normalize_match_text(clean_track_title(title)),
        _normalize_match_text(album_title),
    )

def _load_disk_cache() -> None:
    global _cache_loaded
    with _cache_lock:
        if _cache_loaded:
            return
        _cache_loaded = True
        path = Path(COVER_CACHE_PATH)
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return
        if not isinstance(payload, dict):
            return
        now = time.time()
        for key, entry in payload.items():
            if not isinstance(key, str) or not isinstance(entry, dict):
                continue
            url = entry.get("url")
            created = entry.get("created", 0)
            if (
                isinstance(url, str)
                and url.startswith(("https://", "http://"))
                and isinstance(created, (int, float))
                and 0 <= now - created <= CACHE_TTL_SECONDS
            ):
                parts = key.split("\u001f")
                if len(parts) == 2:
                    parts.append("")  # migrate the pre-2.4 artist/title cache format
                if len(parts) == 3:
                    COVER_CACHE[(parts[0], parts[1], parts[2])] = url


def _persist_cache(key: tuple[str, str, str], url: str) -> None:
    """Persist successful matches only; a transient outage never becomes a miss."""
    path = Path(COVER_CACHE_PATH)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {}
        if path.exists():
            try:
                previous = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(previous, dict):
                    payload = previous
            except (OSError, ValueError, TypeError):
                payload = {}
        payload[f"{key[0]}\u001f{key[1]}\u001f{key[2]}"] = {"url": url, "created": time.time()}
        # Prune old records to keep this file bounded.
        cutoff = time.time() - CACHE_TTL_SECONDS
        payload = {
            cache_key: value
            for cache_key, value in payload.items()
            if isinstance(value, dict)
            and isinstance(value.get("created"), (int, float))
            and value["created"] >= cutoff
        }
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, path)
    except OSError as error:
        log_message(f"Не удалось сохранить кэш обложек: {error!r}")


def _remember_cover(key: tuple[str, str, str], url: str) -> None:
    with _cache_lock:
        COVER_CACHE[key] = url
        _persist_cache(key, url)


def find_cover(
    artist: str,
    title: str,
    album_title: str = "",
    duration_seconds: int = 0,
    discogs_token: str = "",
) -> str | None:
    """Find and cache exact-match artwork using independent catalogue sources.

    Successful URLs survive application restarts. Negative results are not
    persisted, because an empty result can simply mean that a provider is blocked.
    """
    clean_title = clean_track_title(title)
    if not artist.strip() or not clean_title or artist.strip().casefold() == "неизвестный исполнитель":
        return None

    key = _cover_cache_key(artist, clean_title, album_title)
    _load_disk_cache()
    with _cache_lock:
        if key in COVER_CACHE:
            return COVER_CACHE[key]

    providers = (
        ("Yandex Music", lambda a, t: _yandex_music_cover(a, t, album_title, duration_seconds)),
        ("iTunes", lambda a, t: _itunes_cover(a, t, album_title)),
        ("Discogs", lambda a, t: _discogs_cover(a, t, album_title, discogs_token)),
        ("MusicBrainz/Cover Art Archive", _musicbrainz_cover),
    )
    for provider_name, provider in providers:
        now = time.monotonic()
        with _provider_cooldown_lock:
            if now < _provider_cooldowns.get(provider_name, 0.0):
                continue
        try:
            cover = provider(artist, clean_title)
        except (requests.RequestException, ValueError, TypeError, AttributeError, KeyError, RuntimeError) as error:
            with _provider_cooldown_lock:
                _provider_cooldowns[provider_name] = time.monotonic() + PROVIDER_FAILURE_COOLDOWN_SECONDS
            log_message(f"{provider_name} cover lookup failed; paused for 5 minutes: {error!r}")
            continue
        if cover:
            _remember_cover(key, cover)
            log_message(f"Найдена обложка через {provider_name}: {artist} — {clean_title}")
            return cover

    log_message(f"Обложка не найдена ни в одном доступном источнике: {artist} — {clean_title}")
    return None


__all__ = [
    "find_cover",
    "_cover_cache_key",
    "_normalize_match_text",
    "_artist_matches",
    "_title_matches",
]
