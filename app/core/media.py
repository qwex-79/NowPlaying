from __future__ import annotations
import asyncio, re
from datetime import datetime, timezone
from typing import Any
from .common import MediaTrack, BROWSER_HINTS, calculate_position, clean_track_title, is_browser
from app.infrastructure.logging import log_message

MEDIA_READ_TIMEOUT = 5.0
YOUTUBE_TOPIC_RE = re.compile(r"\s+[-–—]\s+(?:topic|тема)$", re.IGNORECASE)
_last_seen_idle: dict[str, datetime] = {}  # by app id


async def _read_properties(session: Any) -> Any:
    """Read the track's metadata, giving up on a player that has frozen.

    asyncio.wait_for() would hang too: after the first cancel winrt keeps waiting
    for the player's answer, and only the second one makes it stop.
    """
    request = asyncio.ensure_future(session.try_get_media_properties_async())
    done, _ = await asyncio.wait({request}, timeout=MEDIA_READ_TIMEOUT)
    if not done:
        request.cancel()
        await asyncio.sleep(0)
        request.cancel()
        raise TimeoutError("плеер не отвечает")
    return request.result()


def _text(properties: Any, name: str) -> str:
    """Read a text property without the half of an emoji that a player may leave when cutting it.

    Such a half cannot be encoded, so the log and every cover catalogue would fail on it.
    """
    value = str(getattr(properties, name, "") or "")
    return value.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "ignore").strip()


def _artist_and_album(properties: Any, app_id: str) -> tuple[str, str]:
    """Return the artist and album without what some players add to the artist."""
    artist = _text(properties, "artist") or _text(properties, "album_artist")
    album = _text(properties, "album_title")
    if not album and "applemusic" in app_id.casefold():
        # Apple Music for Windows sends "<artist> — <album>" as the artist and no album.
        artist, _, album = (part.strip() for part in artist.partition(" — "))
    # YouTube calls its auto-generated artist channels "<artist> - Topic", «- тема» in Russian.
    return YOUTUBE_TOPIC_RE.sub("", artist), album


async def read_current_media(manager: Any, only_browsers: bool, show_when_paused: bool) -> MediaTrack | None:
    """Choose a playing session, preferring the current Windows media session."""
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus

    sessions = list(manager.get_sessions() or [])
    current = manager.get_current_session()
    if current is not None:
        sessions = [current] + [session for session in sessions if session is not current]

    playing_sessions: list[tuple[Any, str]] = []
    paused_sessions: list[tuple[Any, str]] = []
    idle_apps: set[str] = set()
    playback_read_errors = 0

    for session in sessions:
        app_id = str(getattr(session, "source_app_user_model_id", "") or "")
        if only_browsers and not is_browser(app_id):
            continue

        try:
            playback = session.get_playback_info()
            if playback is None:
                continue
            status = playback.playback_status
        except Exception:
            playback_read_errors += 1
            continue

        if status == PlaybackStatus.PLAYING:
            playing_sessions.append((session, app_id))
        else:
            idle_apps.add(app_id)
            if show_when_paused and status == PlaybackStatus.PAUSED:
                paused_sessions.append((session, app_id))

    # A player with several sessions is idle only when none of them is playing.
    idle_apps.difference_update(app_id for _session, app_id in playing_sessions)
    _last_seen_idle.update(dict.fromkeys(idle_apps, datetime.now(timezone.utc)))

    if playback_read_errors and not playing_sessions and not paused_sessions:
        raise RuntimeError("Не удалось надёжно прочитать состояние медиасессий Windows")

    # Prefer any actively playing session over a paused current session.
    candidates = playing_sessions or paused_sessions
    property_read_errors = 0
    for session, app_id in candidates:
        try:
            properties = await _read_properties(session)
        except Exception as error:
            property_read_errors += 1
            log_message(f"Не удалось получить свойства медиасессии {app_id!r}: {error!r}")
            continue

        title = _text(properties, "title")
        if not title:
            continue

        artist, album = _artist_and_album(properties, app_id)
        if not artist and " - " in title:
            artist, title = [part.strip() for part in title.split(" - ", 1)]
        title = clean_track_title(title)
        if not artist:
            artist = "Неизвестный исполнитель"

        try:
            status = session.get_playback_info().playback_status
            is_playing = status == PlaybackStatus.PLAYING
            is_paused = status == PlaybackStatus.PAUSED
        except Exception:
            is_playing = False
            is_paused = False

        try:
            timeline = session.get_timeline_properties()
        except Exception:
            timeline = None

        duration, position = calculate_position(timeline, is_playing, _last_seen_idle.get(app_id))
        source = app_id.split("!", 1)[0].strip() or "Приложение Windows"
        source = source.replace(".exe", "")

        return MediaTrack(
            title=title,
            artist=artist,
            source=source,
            app_id=app_id,
            is_paused=is_paused,
            duration_seconds=duration,
            position_seconds=position,
            album_title=album,
        )

    if candidates and property_read_errors == len(candidates):
        raise RuntimeError("Не удалось прочитать свойства активных медиасессий Windows")
    return None


