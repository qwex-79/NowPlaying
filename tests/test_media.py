"""Tests for the text sent to Discord and for reading Windows media sessions."""
from __future__ import annotations

import asyncio
import subprocess
import sys
import time
import types
import unittest
from datetime import datetime, timedelta, timezone
from enum import IntEnum
from pathlib import Path
from unittest.mock import patch

from app.core import media
from app.core.common import MediaTrack, clean_track_title, clip_text

PROJECT_DIR = Path(__file__).resolve().parents[1]


class PlaybackStatus(IntEnum):
    PLAYING = 4
    PAUSED = 5


class FakeSession:
    def __init__(self, app_id: str = "Player.exe", *, frozen: bool = False, **properties: str) -> None:
        self.source_app_user_model_id = app_id
        self.frozen = frozen
        self.properties = types.SimpleNamespace(**properties)
        self.status = PlaybackStatus.PLAYING
        self.timeline = None

    async def try_get_media_properties_async(self):
        if self.frozen:
            try:
                await asyncio.sleep(3600)
            except asyncio.CancelledError:
                await asyncio.sleep(3)  # after one cancel winrt goes on waiting for the player
        return self.properties

    def get_playback_info(self):
        return types.SimpleNamespace(playback_status=self.status)

    def get_timeline_properties(self):
        return self.timeline


def reported(position: int, ago: int, duration: int = 255) -> types.SimpleNamespace:
    """Return a timeline the player reported ``ago`` seconds ago."""
    return types.SimpleNamespace(
        start_time=timedelta(0), end_time=timedelta(seconds=duration), position=timedelta(seconds=position),
        last_updated_time=datetime.now(timezone.utc) - timedelta(seconds=ago),
    )


def read_media(*sessions: FakeSession) -> MediaTrack | None:
    """Run read_current_media for these sessions, the first of which is the current one."""
    manager = types.SimpleNamespace(
        get_sessions=lambda: list(sessions), get_current_session=lambda: sessions[0]
    )
    control = types.ModuleType("winrt.windows.media.control")
    control.GlobalSystemMediaTransportControlsSessionPlaybackStatus = PlaybackStatus
    winrt = {name: types.ModuleType(name) for name in ("winrt", "winrt.windows", "winrt.windows.media")}
    with patch.dict(sys.modules, {**winrt, control.__name__: control}), patch.object(media, "log_message"):
        return asyncio.run(asyncio.wait_for(
            media.read_current_media(manager, only_browsers=False, show_when_paused=False), 10
        ))


class DiscordTextTests(unittest.TestCase):
    @staticmethod
    def _length(text: str) -> int:
        """Count characters the way Discord does."""
        return len(text.encode("utf-16-le")) // 2

    def test_single_character_is_padded_to_the_minimum(self) -> None:
        for title in ("7", "糸", "i", ""):
            with self.subTest(title=title):
                clipped = clip_text(title)
                self.assertEqual(self._length(clipped), 2)
                self.assertTrue(clipped.startswith(title or "♪"))

    def test_text_that_fits_is_not_changed(self) -> None:
        for title in ("U2", "🎵", "Test Track", "x" * 128, "🎵" * 64):
            with self.subTest(title=title):
                self.assertEqual(clip_text(title), title)

    def test_long_text_is_cut_to_the_maximum(self) -> None:
        for title in ("x" * 129, "🎵" * 65, "x" + "🎵" * 64):
            with self.subTest(title=title):
                clipped = clip_text(title)
                self.assertLessEqual(self._length(clipped), 128)
                self.assertTrue(clipped.endswith("…"))

    def test_track_number_is_removed_but_a_numeric_title_is_kept(self) -> None:
        for title, expected in {
            "01. Intro": "Intro", "1.Intro": "Intro", "12) Outro": "Outro", "3 - Song": "Song",
            "7 Rings": "7 Rings", "7.62": "7.62", "2.0": "2.0", "3.14": "3.14",
        }.items():
            with self.subTest(title=title):
                self.assertEqual(clean_track_title(title), expected)


class ReadCurrentMediaTests(unittest.TestCase):
    def setUp(self) -> None:
        patcher = patch.dict(media._last_seen_idle, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_age_of_the_report_is_added_to_the_position(self) -> None:
        player = FakeSession(title="Song", artist="Artist")
        player.timeline = reported(position=60, ago=100)
        self.assertAlmostEqual(read_media(player).position_seconds, 160, delta=1)

    def test_pause_is_not_counted_as_playing(self) -> None:
        player = FakeSession(title="Song", artist="Artist")
        player.timeline = reported(position=60, ago=180)
        player.status = PlaybackStatus.PAUSED
        self.assertIsNone(read_media(player))
        player.status = PlaybackStatus.PLAYING  # and no new report yet
        self.assertAlmostEqual(read_media(player).position_seconds, 60, delta=1)

    def test_paused_session_does_not_affect_another_one_of_the_same_player(self) -> None:
        playing = FakeSession(title="Song", artist="Artist")
        playing.timeline = reported(position=60, ago=100)
        paused = FakeSession(title="Other", artist="Artist")
        paused.status = PlaybackStatus.PAUSED
        self.assertAlmostEqual(read_media(playing, paused).position_seconds, 160, delta=1)

    def test_artist_is_cleared_of_what_players_add_to_it(self) -> None:
        apple_music = "AppleInc.AppleMusicWin_nzyj5cx40ttqa!App"
        for app_id, artist, album, expected in (
            ("Chrome", "Alesana - Topic", "", ("Alesana", "")),
            ("Chrome", "Кино - тема", "", ("Кино", "")),
            ("Chrome", "Hot Topic", "", ("Hot Topic", "")),
            (apple_music, "Alesana — The Emptiness", "", ("Alesana", "The Emptiness")),
            (apple_music, "Alesana", "The Emptiness", ("Alesana", "The Emptiness")),
            ("Player.exe", "Artist — With Dash", "", ("Artist — With Dash", "")),
        ):
            with self.subTest(app_id=app_id, artist=artist, album=album):
                track = read_media(FakeSession(app_id, title="Song", artist=artist, album_title=album))
                self.assertEqual((track.artist, track.album_title), expected)

    def test_title_cut_in_the_middle_of_an_emoji_can_be_encoded(self) -> None:
        track = read_media(FakeSession(title="Song \U0001f3b5 \ud83c", artist="Artist \ud83c"))
        self.assertEqual((track.title, track.artist), ("Song \U0001f3b5", "Artist"))

    def test_frozen_player_does_not_hide_another_one(self) -> None:
        started = time.monotonic()
        with patch.object(media, "MEDIA_READ_TIMEOUT", 0.05):
            track = read_media(FakeSession(frozen=True), FakeSession(title="Song", artist="Artist"))
        self.assertEqual(track.title, "Song")
        self.assertLess(time.monotonic() - started, 2)

    @unittest.skipUnless(sys.platform == "win32", "needs Windows Runtime")
    def test_native_windows_request_is_awaited(self) -> None:
        # A separate process: other tests put stubs in place of the winrt package.
        script = (
            "import asyncio\n"
            "from winrt.windows.storage.streams import InMemoryRandomAccessStream\n"
            "from app.core.media import _read_properties\n"
            "class Session:\n"
            "    def try_get_media_properties_async(self):\n"
            "        return InMemoryRandomAccessStream().flush_async()\n"
            "print(asyncio.run(_read_properties(Session())))\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", script], cwd=PROJECT_DIR, capture_output=True, text=True, timeout=60
        )
        self.assertEqual(result.stdout.strip(), "True", result.stderr)


if __name__ == "__main__":
    unittest.main()
