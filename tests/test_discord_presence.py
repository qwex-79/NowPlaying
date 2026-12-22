"""Monitor tests against a fake Discord that speaks the real IPC protocol.

They use the installed pypresence and a real named pipe (a Unix socket outside
Windows). The pipe has a name of its own, so a running Discord is never touched.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import queue
import struct
import sys
import tempfile
import threading
import time
import types
import unittest
import uuid
from contextlib import contextmanager
from dataclasses import replace
from unittest.mock import patch


def _installed_pypresence() -> types.ModuleType:
    """Return the real library even if test_cover_lookup.py has put its stub in place."""
    module = sys.modules.get("pypresence")
    if getattr(module, "__file__", None):
        return module
    stubs = {
        name: sys.modules.pop(name)
        for name in list(sys.modules) if name.partition(".")[0] == "pypresence"
    }
    try:
        return importlib.import_module("pypresence")
    finally:
        sys.modules.update(stubs)


try:
    pypresence = _installed_pypresence()
except ImportError as error:
    if os.environ.get("CI"):
        raise  # everything is installed there, so a skipped test would only hide a failure
    raise unittest.SkipTest(f"pypresence is not installed: {error}")

from app.core import monitor
from app.core.common import COVER_CACHE, MediaTrack
from app.core.covers import _cover_cache_key

TRACK = MediaTrack(
    title="Test Track", artist="Test Artist", source="Test", app_id="test",
    is_paused=False, duration_seconds=125, position_seconds=0.0,
)
COVER = "https://img.example/cover.jpg"


class _Connection(asyncio.Protocol):
    def __init__(self, discord: FakeDiscord) -> None:
        self.discord = discord
        self.received = b""

    def connection_made(self, transport) -> None:
        self.transport = transport
        self.discord.connections.append(transport)
        self.discord.connected.set()

    def data_received(self, data: bytes) -> None:
        self.received += data
        while len(self.received) >= 8:
            opcode, size = struct.unpack("<II", self.received[:8])
            if len(self.received) < 8 + size:
                return
            payload = json.loads(self.received[8:8 + size])
            self.received = self.received[8 + size:]
            if not self.discord.answers:
                continue
            if opcode == 0:
                self._reply({"cmd": "DISPATCH", "evt": "READY", "data": {"v": 1}})
            elif opcode == 1:
                activity = payload["args"].get("activity")
                self.discord.activities.put(activity)
                self._reply({"cmd": payload["cmd"], "evt": None, "data": activity})

    def _reply(self, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.transport.write(struct.pack("<II", 1, len(body)) + body)


class FakeDiscord:
    """Discord's end of the pipe; every activity it receives goes to ``activities``."""

    def __init__(self, answers: bool = True) -> None:
        self.answers = answers
        self.activities: queue.Queue[dict | None] = queue.Queue()
        self.connected = threading.Event()
        self.connections: list[asyncio.BaseTransport] = []
        self.directory = tempfile.TemporaryDirectory()
        name = f"nowplaying-test-{uuid.uuid4().hex}"
        self.path = (
            rf"\\.\pipe\{name}" if sys.platform == "win32"
            else os.path.join(self.directory.name, name)
        )
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)

    async def _listen(self) -> None:
        def connection() -> _Connection:
            return _Connection(self)

        if sys.platform == "win32":
            [self.server] = await self.loop.start_serving_pipe(connection, self.path)
        else:
            self.server = await self.loop.create_unix_server(connection, self.path)

    async def _drop_connections(self) -> None:
        while self.connections:
            self.connections.pop().close()
        await asyncio.sleep(0.05)  # let the transports finish closing

    def _run(self, coroutine) -> None:
        asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(5)

    def restart(self) -> None:
        """Break the connections as an exiting Discord does; new ones are accepted at once."""
        self._run(self._drop_connections())

    def __enter__(self) -> FakeDiscord:
        self.thread.start()
        self._run(self._listen())
        return self

    def __exit__(self, *_exc_info) -> None:
        self.loop.call_soon_threadsafe(self.server.close)
        self._run(self._drop_connections())
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)
        self.loop.close()
        self.directory.cleanup()


class Monitoring:
    """A running monitor_loop with a player that keeps playing ``track``."""

    def __init__(self, track: MediaTrack) -> None:
        self.track = track
        self.stop_event = threading.Event()
        self.events: queue.Queue = queue.Queue()
        self.log: list[str] = []
        self.started = time.monotonic()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        asyncio.run(monitor.monitor_loop({"show_when_paused": True}, self.stop_event, self.events))

    async def read(self, *_args, **_kwargs) -> MediaTrack:
        return replace(self.track, position_seconds=time.monotonic() - self.started)

    def stop(self, timeout: float = 5.0) -> bool:
        """Stop the loop; tell whether it managed to do so in time."""
        self.stop_event.set()
        self.thread.join(timeout)
        return not self.thread.is_alive()

    def wait_for(self, *expected) -> None:
        """Wait for an event the window would receive."""
        deadline = time.monotonic() + 5
        while self.events.get(timeout=max(0.01, deadline - time.monotonic())) != expected:
            pass


@contextmanager
def monitoring(discord: FakeDiscord | None, track: MediaTrack = TRACK, find_cover=lambda *_a, **_k: None):
    control = types.ModuleType("winrt.windows.media.control")

    class MediaManager:
        @classmethod
        async def request_async(cls):
            return cls()

    control.GlobalSystemMediaTransportControlsSessionManager = MediaManager
    winrt = {name: types.ModuleType(name) for name in ("winrt", "winrt.windows", "winrt.windows.media")}
    run = Monitoring(track)
    with patch.dict(sys.modules, {**winrt, control.__name__: control}), patch.multiple(
        monitor,
        Presence=pypresence.Presence,
        read_current_media=run.read,
        find_cover=find_cover,
        log_message=run.log.append,
        POLL_INTERVAL=0.01,
        DISCORD_RETRY_INTERVAL=0.05,
        RPC_HANDSHAKE_TIMEOUT=0.2,
    ), patch.object(
        pypresence.baseclient, "get_ipc_path", return_value=discord.path if discord else None
    ):
        run.thread.start()
        try:
            yield run
        finally:
            run.stop()


def _length(activity: dict) -> int:
    """Return the track length in seconds as the card shows it."""
    return (activity["timestamps"]["end"] - activity["timestamps"]["start"]) // 1000


class DiscordPresenceTests(unittest.TestCase):
    def setUp(self) -> None:
        COVER_CACHE.clear()
        self.addCleanup(COVER_CACHE.clear)

    def test_restarted_discord_gets_the_current_track_again(self) -> None:
        with FakeDiscord() as discord, monitoring(discord):
            before = discord.activities.get(timeout=5)
            discord.restart()
            after = discord.activities.get(timeout=5)
        self.assertEqual(before["details"], "Test Track")
        self.assertEqual(after["details"], "Test Track")

    def test_silent_discord_does_not_prevent_stopping(self) -> None:
        with FakeDiscord(answers=False) as discord, monitoring(discord) as run:
            self.assertTrue(discord.connected.wait(5))
            self.assertTrue(run.stop())

    def test_closed_discord_is_logged_once(self) -> None:
        with monitoring(None) as run:
            for _attempt in range(3):
                run.wait_for("rpc", "error", "Discord RPC недоступен")
        self.assertEqual(len(run.log), 1, run.log)

    def test_stopping_does_not_wait_for_the_cover_lookup(self) -> None:
        release = threading.Event()
        self.addCleanup(release.set)
        with FakeDiscord() as discord, monitoring(discord, find_cover=lambda *_a, **_k: release.wait(30)) as run:
            run.wait_for("cover_state", "pending", "Поиск…")
            self.assertTrue(run.stop())

    def test_cached_cover_is_reported_to_the_window(self) -> None:
        COVER_CACHE[_cover_cache_key(TRACK.artist, TRACK.title)] = COVER
        with FakeDiscord() as discord, monitoring(discord) as run:
            run.wait_for("cover_state", "ok", "Найдена и отправлена")
            self.assertEqual(discord.activities.get(timeout=5)["assets"]["large_image"], COVER)

    def test_timeline_is_added_when_the_player_reports_it_late(self) -> None:
        with FakeDiscord() as discord, monitoring(discord, replace(TRACK, duration_seconds=0)) as run:
            self.assertNotIn("timestamps", discord.activities.get(timeout=5))
            run.track = TRACK
            self.assertEqual(_length(discord.activities.get(timeout=5)), 125)

    def test_late_duration_is_corrected_right_after_the_cover(self) -> None:
        release = threading.Event()
        self.addCleanup(release.set)

        def find_cover(*_args, **_kwargs) -> str:
            release.wait(30)
            COVER_CACHE[_cover_cache_key(TRACK.artist, TRACK.title)] = COVER
            return COVER

        with FakeDiscord() as discord, monitoring(discord, find_cover=find_cover) as run:
            first = discord.activities.get(timeout=5)
            run.track = replace(TRACK, duration_seconds=300)
            with self.assertRaises(queue.Empty):
                discord.activities.get(timeout=0.2)
            release.set()
            with_cover = discord.activities.get(timeout=5)
            corrected = discord.activities.get(timeout=5)

        self.assertEqual(_length(first), 125)
        self.assertEqual(with_cover["timestamps"], first["timestamps"])
        self.assertEqual(with_cover["assets"]["large_image"], COVER)
        self.assertEqual(_length(corrected), 300)
        self.assertEqual(corrected["assets"]["large_image"], COVER)

    def test_late_duration_does_not_wait_for_the_cover_of_a_skipped_track(self) -> None:
        release = threading.Event()
        self.addCleanup(release.set)
        with FakeDiscord() as discord, monitoring(discord, find_cover=lambda *_a, **_k: release.wait(30) and None) as run:
            run.wait_for("cover_state", "pending", "Поиск…")
            discord.activities.get(timeout=5)
            run.track = replace(TRACK, title="Next Track")
            self.assertEqual(_length(discord.activities.get(timeout=5)), 125)
            run.track = replace(TRACK, title="Next Track", duration_seconds=300)
            self.assertEqual(_length(discord.activities.get(timeout=5)), 300)

    def test_live_stream_is_not_published_again_as_it_gets_longer(self) -> None:
        shown = (0, 100_000)
        after_a_minute = (0, 160_000)
        self.assertFalse(monitor._timeline_outdated(shown, after_a_minute, shown_for_ms=60_000, cover_pending=False))
        self.assertTrue(monitor._timeline_outdated(shown, after_a_minute, shown_for_ms=2_000, cover_pending=False))


if __name__ == "__main__":
    unittest.main()
