from __future__ import annotations
from typing import Any
from .common import MediaTrack, BROWSER_HINTS, calculate_position, clean_track_title, is_browser
from app.infrastructure.logging import log_message

async def read_current_media(manager: Any, only_browsers: bool, show_when_paused: bool) -> MediaTrack | None:
    """Choose a playing session, preferring the current Windows media session."""
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus

    sessions = list(manager.get_sessions() or [])
    current = manager.get_current_session()
    if current is not None:
        sessions = [current] + [session for session in sessions if session is not current]

    playing_sessions: list[tuple[Any, str]] = []
    paused_sessions: list[tuple[Any, str]] = []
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
        elif show_when_paused and status == PlaybackStatus.PAUSED:
            paused_sessions.append((session, app_id))

    if playback_read_errors and not playing_sessions and not paused_sessions:
        raise RuntimeError("Не удалось надёжно прочитать состояние медиасессий Windows")

    # Prefer any actively playing session over a paused current session.
    candidates = playing_sessions or paused_sessions
    property_read_errors = 0
    for session, app_id in candidates:
        try:
            properties = await session.try_get_media_properties_async()
        except Exception as error:
            property_read_errors += 1
            log_message(f"Не удалось получить свойства медиасессии {app_id!r}: {error!r}")
            continue

        title = str(getattr(properties, "title", "") or "").strip()
        if not title:
            continue

        artist = str(getattr(properties, "artist", "") or "").strip()
        if not artist:
            artist = str(getattr(properties, "album_artist", "") or "").strip()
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

        duration, position = calculate_position(timeline, is_playing)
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
            album_title=str(getattr(properties, "album_title", "") or "").strip(),
        )

    if candidates and property_read_errors == len(candidates):
        raise RuntimeError("Не удалось прочитать свойства активных медиасессий Windows")
    return None


