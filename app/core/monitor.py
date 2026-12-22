from __future__ import annotations
import asyncio, concurrent.futures, queue, threading, time, sys
from datetime import datetime, timezone
from typing import Any
from pypresence import Presence
from pypresence.types import ActivityType, StatusDisplayType
from .common import (
    APP_ID, COVER_CACHE, DISCORD_RETRY_INTERVAL, POLL_INTERVAL,
    clip_text,
)
from app.infrastructure.logging import log_message
from .covers import find_cover, _cover_cache_key
from .media import read_current_media

RPC_HANDSHAKE_TIMEOUT = 5.0
TIMELINE_TOLERANCE_MS = 5000


def _rpc_thread_init() -> None:
    """pypresence is synchronous and drives its own asyncio loop.

    It must run on a dedicated thread whose loop is NOT the GSMTC loop.
    """
    asyncio.set_event_loop(asyncio.new_event_loop())


def _rpc_connect() -> Presence:
    client = Presence(APP_ID)
    try:
        # Presence.connect() waits for Discord's greeting without a limit. A Discord
        # that is still loading would block the monitor and even stopping it.
        client.loop.run_until_complete(
            asyncio.wait_for(client.handshake(), RPC_HANDSHAKE_TIMEOUT)
        )
    except Exception:
        _rpc_close(client)
        client.loop.close()  # close() above fails early when there was no connection at all
        raise
    return client


def _rpc_is_alive(client: Presence) -> bool:
    """Notice that Discord has exited while there is nothing new to send.

    pypresence reads only after it writes, so without this check a restarted
    Discord would not get the current track until the next one started.
    """
    try:
        # Discord sends nothing on its own: silence means it is there, b"" is the end.
        return bool(client.loop.run_until_complete(
            asyncio.wait_for(client.sock_reader.read(4096), 0.01)
        ))
    except asyncio.TimeoutError:
        return True
    except Exception:
        return False


def _rpc_close(client: Presence | None, clear: bool = False) -> None:
    if client is None:
        return
    if clear:
        try:
            client.clear()
        except Exception:
            pass
    try:
        client.close()
    except Exception:
        pass


def _status_display_type(is_paused: bool) -> StatusDisplayType:
    """Choose the field Discord shows in the member list so it reads as the artist.

    This setting does not affect the card header, which always shows ``name``.
    On pause ``state`` is "Пауза • <artist>", so the list uses ``name`` instead.
    """
    return StatusDisplayType.NAME if is_paused else StatusDisplayType.STATE


def _timeline_outdated(
    shown: tuple[int, int] | None,
    current: tuple[int, int] | None,
    shown_for_ms: int,
    cover_pending: bool,
) -> bool:
    """Compare the timeline shown in Discord with the one the player reports now.

    A player can report a new title before its duration and position, so a track may
    have been published without a timeline or with the length of the previous one.
    """
    if current is None:
        return False
    if shown is None:
        return True
    if abs(current[0] - shown[0]) > TIMELINE_TOLERANCE_MS:
        return True  # the user has seeked
    # A live stream gets longer simply because it goes on; that needs no update.
    length_change = abs((current[1] - current[0]) - (shown[1] - shown[0]))
    # The cover must arrive with the published timeline, so a new length waits for it.
    return not cover_pending and length_change > TIMELINE_TOLERANCE_MS + shown_for_ms


def _start_cover_lookup(*args: Any, **kwargs: Any) -> asyncio.Future[str | None]:
    """Run find_cover on a daemon thread, so that stopping never waits for catalogues.

    A miss takes over ten seconds, and asyncio.run() waits for to_thread() calls.
    """
    result: concurrent.futures.Future[str | None] = concurrent.futures.Future()
    result.set_running_or_notify_cancel()

    def run() -> None:
        try:
            result.set_result(find_cover(*args, **kwargs))
        except Exception as error:
            result.set_exception(error)

    threading.Thread(target=run, name="CoverLookup", daemon=True).start()
    return asyncio.wrap_future(result)


async def monitor_loop(config: dict[str, Any], stop_event: threading.Event, events: queue.Queue) -> None:
    """Poll Windows media sessions; run synchronous pypresence on its own thread."""
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as MediaManager

    def emit(kind: str, *values: Any) -> None:
        events.put((kind, *values))

    last_status: str | None = None
    last_track_event: tuple[str, str, str, str, bool] | None = None
    last_source_event: str | None = None
    media_state_is_error = False

    def set_status(message: str) -> None:
        nonlocal last_status
        if message != last_status:
            emit("status", message)
            last_status = message

    emit("media_state", "pending", "Подключение…")
    manager = await MediaManager.request_async()
    emit("media_state", "ok", "Подключена")
    emit("source", "Windows Media Session подключена")
    set_status("Ожидание музыки…")

    rpc_executor = concurrent.futures.ThreadPoolExecutor(
        max_workers=1,
        thread_name_prefix="DiscordRPC",
        initializer=_rpc_thread_init,
    )
    loop = asyncio.get_running_loop()

    async def rpc_call(function, *args, **kwargs):
        return await loop.run_in_executor(
            rpc_executor,
            lambda: function(*args, **kwargs),
        )

    rpc: Presence | None = None
    last_rpc_error: str | None = None
    next_rpc_attempt = 0.0
    displayed_signature: tuple[str, str, str, str, bool] | None = None
    displayed_timestamps: tuple[int, int] | None = None
    displayed_at_ms = 0
    cover_task: asyncio.Future[str | None] | None = None
    cover_task_key: tuple[str, str, str] | None = None
    cover_task_discogs_token: str | None = None
    cover_attempted_key: tuple[str, str, str] | None = None
    last_discogs_token = str(config.get("discogs_token", ""))

    async def drop_rpc() -> None:
        """Forget a broken connection; reconnecting publishes the current track again."""
        nonlocal rpc, displayed_signature, displayed_timestamps, next_rpc_attempt
        await rpc_call(_rpc_close, rpc)
        rpc = None
        displayed_signature = None
        displayed_timestamps = None
        next_rpc_attempt = time.monotonic() + DISCORD_RETRY_INTERVAL
        emit("rpc", "error", "Соединение Discord RPC потеряно")

    try:
        while not stop_event.is_set():
            now_monotonic = time.monotonic()
            current_discogs_token = str(config.get("discogs_token", ""))
            if current_discogs_token != last_discogs_token:
                last_discogs_token = current_discogs_token
                if cover_task is None:
                    # A newly saved token must re-run lookup for the same track.
                    cover_attempted_key = None

            if rpc is not None and not await rpc_call(_rpc_is_alive, rpc):
                log_message("Discord закрыл соединение")
                await drop_rpc()
                set_status("Discord закрыл соединение; переподключаюсь…")

            if rpc is None and now_monotonic >= next_rpc_attempt:
                try:
                    rpc = await rpc_call(_rpc_connect)
                    last_rpc_error = None
                    displayed_signature = None
                    displayed_timestamps = None
                    emit("rpc", "connected", "Discord RPC подключён")
                    set_status("Discord подключён; проверяю активность…")
                except Exception as error:
                    rpc = None
                    emit("rpc", "error", "Discord RPC недоступен")
                    next_rpc_attempt = now_monotonic + DISCORD_RETRY_INTERVAL
                    error_name = type(error).__name__
                    error_detail = " ".join(str(error).split())[:90]
                    detail_suffix = f": {error_detail}" if error_detail else ""
                    set_status(
                        f"Discord RPC: нет подключения ({error_name}){detail_suffix}. "
                        "Проверьте Discord Desktop; повтор через 6 сек."
                    )
                    if repr(error) != last_rpc_error:  # not every 6 seconds while Discord is closed
                        last_rpc_error = repr(error)
                        log_message(f"Ошибка подключения Discord RPC: {error!r}")

            media_read_failed = False
            try:
                track = await read_current_media(
                    manager,
                    only_browsers=False,
                    show_when_paused=bool(config.get("show_when_paused", False)),
                )
            except Exception as error:
                track = None
                media_read_failed = True
                emit("media_state", "error", f"Ошибка: {type(error).__name__}")
                media_state_is_error = True
                set_status(f"Ошибка Windows Media Session: {type(error).__name__}")
                log_message(f"Ошибка чтения GSMTC: {error!r}")

            if stop_event.is_set():
                break

            # Recover the visible media-service state after a transient read failure.
            if not media_read_failed and media_state_is_error:
                emit("media_state", "ok", "Подключена")
                media_state_is_error = False

            # A temporary GSMTC read failure is not the same as "no music".
            # Keep the last Discord activity and visible track until the next poll.
            if media_read_failed:
                await asyncio.sleep(POLL_INTERVAL)
                continue

            if track is None:
                # A later return of the same song is a new playback attempt.
                cover_attempted_key = None
                if last_track_event is not None:
                    emit("track", "Музыка не обнаружена", "Ожидание медиаплеера")
                    last_track_event = None
                if last_source_event != "Источник: —":
                    emit("source", "Источник: —")
                    last_source_event = "Источник: —"
                if rpc is not None and displayed_signature is not None:
                    try:
                        await rpc_call(rpc.clear)
                        displayed_signature = None
                        displayed_timestamps = None
                    except Exception as error:
                        log_message(f"Ошибка очистки Discord presence: {error!r}")
                        await drop_rpc()
                if rpc is not None:
                    set_status("Discord подключён; мониторинг работает")
            else:
                event_signature = track.signature
                if event_signature != last_track_event:
                    emit("track", track.title, track.artist)
                    last_track_event = event_signature
                source_text = f"Источник: {track.source}"
                if source_text != last_source_event:
                    emit("source", source_text)
                    last_source_event = source_text

                signature = track.signature
                if rpc is not None:
                    now_ms = int(time.time() * 1000)
                    timestamps: tuple[int, int] | None = None
                    if track.duration_seconds > 0 and not track.is_paused:
                        start_ms = max(0, now_ms - int(track.position_seconds * 1000))
                        timestamps = (start_ms, start_ms + track.duration_seconds * 1000)

                    cover_key = _cover_cache_key(track.artist, track.title, track.album_title)
                    if displayed_signature != signature or _timeline_outdated(
                        displayed_timestamps,
                        timestamps,
                        shown_for_ms=now_ms - displayed_at_ms,
                        cover_pending=cover_task is not None and cover_task_key == cover_key,
                    ):
                        state = track.artist
                        if track.is_paused:
                            state = f"Пауза • {state}"

                        payload: dict[str, Any] = {
                            "activity_type": ActivityType.LISTENING,
                            "status_display_type": _status_display_type(track.is_paused),
                            "name": clip_text(track.artist),
                            "details": clip_text(track.title),
                            "state": clip_text(state),
                        }
                        cover_url = COVER_CACHE.get(cover_key)
                        if cover_url:
                            payload["large_image"] = cover_url
                        if timestamps is not None:
                            payload["start"], payload["end"] = timestamps

                        try:
                            # Publish immediately; cover lookup must not delay a new track.
                            await rpc_call(rpc.update, **payload)
                            displayed_signature = signature
                            displayed_timestamps = timestamps
                            displayed_at_ms = now_ms
                            if cover_url:
                                emit("cover_state", "ok", "Найдена и отправлена")
                            set_status("Трек отправлен в Discord")
                        except Exception as error:
                            log_message(f"Ошибка обновления Discord presence: {error!r}")
                            await drop_rpc()
                            set_status(
                                f"Ошибка отправки Discord RPC: {type(error).__name__}: "
                                f"{' '.join(str(error).split())[:100]}"
                            )
                    else:
                        set_status("Мониторинг работает")

            # Consume a completed lookup only after reading the current track.
            # A result for a previous song is discarded, never applied to a new one.
            if cover_task is not None and cover_task.done():
                completed_key = cover_task_key
                completed_discogs_token = cover_task_discogs_token
                try:
                    completed_cover = cover_task.result()
                except asyncio.CancelledError:
                    completed_cover = None
                except Exception as error:
                    completed_cover = None
                    log_message(f"Неожиданная ошибка поиска обложки: {error!r}")
                cover_task = None
                cover_task_key = None
                cover_task_discogs_token = None

                if (
                    not completed_cover
                    and completed_discogs_token != str(config.get("discogs_token", ""))
                ):
                    # The failed search used old credentials; retry this track
                    # with the newly saved token instead of waiting for next song.
                    cover_attempted_key = None

                if (
                    not completed_cover
                    and track is not None
                    and _cover_cache_key(track.artist, track.title, track.album_title) == completed_key
                ):
                    emit("cover_state", "neutral", "Не найдена")
                if (
                    completed_cover
                    and track is not None
                    and _cover_cache_key(track.artist, track.title, track.album_title) == completed_key
                    and displayed_signature == track.signature
                    and rpc is not None
                ):
                    try:
                        cover_payload: dict[str, Any] = {
                            "activity_type": ActivityType.LISTENING,
                            "status_display_type": _status_display_type(track.is_paused),
                            "name": clip_text(track.artist),
                            "details": clip_text(track.title),
                            "state": clip_text(
                                f"Пауза • {track.artist}" if track.is_paused else track.artist
                            ),
                            "large_image": completed_cover,
                        }
                        # Keep the exact timeline from the already-published activity.
                        # Rebuilding it from the delayed cover lookup's sampled position
                        # makes Discord's progress bar jump when the artwork arrives.
                        # Reuse the exact timestamp pair sent with the original
                        # activity. Recomputing either endpoint when the image arrives
                        # can make Discord restart or shift its progress indicator.
                        if displayed_timestamps is not None:
                            cover_payload["start"], cover_payload["end"] = displayed_timestamps

                        # pypresence sends a complete SET_ACTIVITY payload on every
                        # update, so repeat the text and the original timestamps as well as assets.
                        await rpc_call(rpc.update, **cover_payload)
                        emit("cover", completed_cover)
                        emit("cover_state", "ok", "Найдена и отправлена")
                        set_status("Обложка найдена и отправлена в Discord")
                    except Exception as error:
                        log_message(f"Ошибка отправки обложки в Discord: {error!r}")
                        await drop_rpc()
                        set_status(f"Ошибка отправки обложки: {type(error).__name__}")

            # At most one lookup runs at a time. If the user changes tracks while
            # it is running, its result is discarded and the current track is next.
            if track is not None and rpc is not None:
                cover_key = _cover_cache_key(track.artist, track.title, track.album_title)
                has_cached_cover = cover_key in COVER_CACHE
                if (
                    not has_cached_cover
                    and cover_task is None
                    and cover_attempted_key != cover_key
                ):
                    cover_attempted_key = cover_key
                    cover_task_key = cover_key
                    cover_task_discogs_token = str(config.get("discogs_token", ""))
                    cover_task = _start_cover_lookup(
                        track.artist,
                        track.title,
                        album_title=track.album_title,
                        duration_seconds=track.duration_seconds,
                        discogs_token=cover_task_discogs_token,
                    )
                    emit("cover_state", "pending", "Поиск…")
                    log_message(
                        f"Запущен поиск обложки: {track.artist} — {track.title}; "
                        f"альбом={track.album_title or 'не передан'}; "
                        f"длительность={track.duration_seconds}s"
                    )

            await asyncio.sleep(POLL_INTERVAL)

    finally:
        if cover_task is not None and not cover_task.done():
            cover_task.cancel()
            try:
                await cover_task
            except asyncio.CancelledError:
                pass
        try:
            await rpc_call(_rpc_close, rpc, displayed_signature is not None)
        except Exception as error:
            log_message(f"Ошибка завершения Discord RPC: {error!r}")
        rpc_executor.shutdown(wait=True, cancel_futures=True)
        emit("rpc", "stopped", "Discord RPC остановлен")
        emit("status", "Остановлено")


def monitor_worker(config: dict[str, Any], stop_event: threading.Event, events: queue.Queue) -> None:
    try:
        if sys.platform != "win32":
            raise RuntimeError("Приложение предназначено для Windows 10/11")
        asyncio.run(monitor_loop(config, stop_event, events))
    except ModuleNotFoundError as error:
        events.put(("fatal", "Не найдена Windows Media библиотека. Запустите start.bat для установки зависимостей."))
        log_message(f"Не найден модуль: {error!r}")
    except Exception as error:
        events.put(("fatal", f"Не удалось запустить мониторинг: {type(error).__name__}: {error}"))
        log_message(f"Критическая ошибка мониторинга: {error!r}")


