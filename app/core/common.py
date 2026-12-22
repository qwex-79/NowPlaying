"""Shared media-domain types, constants and small deterministic helpers."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.version import __version__

APP_ID = "1584645113928229088"
POLL_INTERVAL = 2.0
DISCORD_RETRY_INTERVAL = 6.0
# A digit right after the separator means a number like "7.62", not a track number.
TRACK_NUMBER_RE = re.compile(r"^\s*(?:0\d(?:\s*[.)_\-–—]\s*|\s+)|\d{1,3}(?:\s*[.)_](?!\d)\s*|\s+[-–—]\s+))")
HTTP_HEADERS = {"User-Agent": f"NowPlaying/{__version__} (Windows desktop utility; Discord Rich Presence cover lookup)"}
COVER_CACHE: dict[tuple[str, str, str], str] = {}
BROWSER_HINTS = (
    "chrome", "msedge", "microsoftedge", "firefox", "brave",
    "opera", "vivaldi", "yandex", "arc",
)


@dataclass(frozen=True)
class MediaTrack:
    title: str
    artist: str
    source: str
    app_id: str
    is_paused: bool
    duration_seconds: int
    position_seconds: float
    album_title: str = ""

    @property
    def signature(self) -> tuple[str, str, str, str, bool]:
        return (
            self.title.casefold(), self.artist.casefold(), self.album_title.casefold(),
            self.app_id.casefold(), self.is_paused,
        )


def clip_text(value: str, limit: int = 128) -> str:
    """Fit text into the 2-128 characters Discord accepts.

    Discord rejects the whole activity otherwise. It counts UTF-16 units, so an
    emoji takes two characters. A single-character name gets an invisible second one.
    """
    value = " ".join(str(value or "").split()) or "♪"
    units = value.encode("utf-16-le", "surrogatepass")
    if len(units) > limit * 2:
        return units[: (limit - 1) * 2].decode("utf-16-le", "ignore").rstrip() + "…"
    return value + "\u200b" if len(units) == 2 else value


def clean_track_title(title: str) -> str:
    """Remove common leading album track numbers without damaging titles like 7 Rings or 7.62."""
    cleaned = TRACK_NUMBER_RE.sub("", title).strip()
    return cleaned or title.strip()


def is_browser(app_id: str) -> bool:
    normalized = (app_id or "").casefold()
    return any(hint in normalized for hint in BROWSER_HINTS)


def seconds_between(end_time: Any, start_time: Any) -> int:
    try:
        return max(0, int((end_time - start_time).total_seconds()))
    except (AttributeError, TypeError, ValueError):
        return 0


def calculate_position(
    timeline: Any, is_playing: bool, last_seen_idle: datetime | None = None,
) -> tuple[int, float]:
    """Return duration and estimated current position from GSMTC timeline data.

    The reported position is as old as the report, so its age is added. After a pause
    the report can still be from before it; the pause itself must not count as playing.
    """
    if timeline is None:
        return 0, 0.0

    duration = seconds_between(timeline.end_time, timeline.start_time)
    try:
        position = max(0.0, float(timeline.position.total_seconds()))
    except (AttributeError, TypeError, ValueError):
        position = 0.0

    if is_playing:
        try:
            updated_at = timeline.last_updated_time
            if updated_at is not None:
                if updated_at.tzinfo is None:
                    updated_at = updated_at.replace(tzinfo=timezone.utc)
                updated_at = updated_at.astimezone(timezone.utc)
                if last_seen_idle is not None:
                    updated_at = max(updated_at, last_seen_idle)
                elapsed = (datetime.now(timezone.utc) - updated_at).total_seconds()
                position += max(0.0, elapsed)
        except (AttributeError, TypeError, ValueError, OverflowError):
            pass

    if duration > 0:
        position = min(position, float(duration))
    return duration, position
