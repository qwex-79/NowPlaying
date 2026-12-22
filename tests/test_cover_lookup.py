"""Network-free tests for cover lookup, persistence, and monitor event behavior."""
from __future__ import annotations

import asyncio
import os
import queue
import sys
import tempfile
import threading
import time
import types
import unittest
from enum import IntEnum
from pathlib import Path
from unittest.mock import patch

PROJECT_DIR = Path(__file__).resolve().parents[1]

# Stub the synchronous Discord client so monitor tests run without Discord IPC.
pypresence_stub = types.ModuleType("pypresence")
pypresence_stub.Presence = type("Presence", (), {})
pypresence_stub.__path__ = []
sys.modules.setdefault("pypresence", pypresence_stub)
pypresence_types_stub = types.ModuleType("pypresence.types")


class ActivityType(IntEnum):
    LISTENING = 2


class StatusDisplayType(IntEnum):
    NAME = 0
    STATE = 1
    DETAILS = 2


pypresence_types_stub.ActivityType = ActivityType
pypresence_types_stub.StatusDisplayType = StatusDisplayType
sys.modules.setdefault("pypresence.types", pypresence_types_stub)

import requests

from app.core.common import COVER_CACHE, MediaTrack
from app.core import covers as covers_module
from app.core.cover_providers import itunes as itunes_provider
from app.core import monitor as monitor_module
from app.core.covers import _artist_matches, _cover_cache_key, _title_matches, find_cover
from app.services import settings as settings_module


class FakeResponse:
    def __init__(self, data: dict, status_code: int = 200):
        self._data = data
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self) -> dict:
        return self._data


class CoverLookupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        covers_module.COVER_CACHE_PATH = Path(self.temp_dir.name) / "cover_cache.json"
        covers_module.COVER_CACHE.clear()
        covers_module._cache_loaded = False
        itunes_provider._itunes_last_request = 0.0
        covers_module._provider_cooldowns.clear()
        itunes_provider.ITUNES_MIN_INTERVAL_SECONDS = 0.0
        self.yandex_patcher = patch.object(covers_module, "_yandex_music_cover", return_value=None)
        self.yandex_patcher.start()
        # The fake RPC clients below have no pipe; test_discord_connection.py uses a real one.
        self.alive_patcher = patch.object(monitor_module, "_rpc_is_alive", return_value=True)
        self.alive_patcher.start()

    def tearDown(self) -> None:
        covers_module.COVER_CACHE.clear()
        covers_module._cache_loaded = False
        covers_module._provider_cooldowns.clear()
        self.yandex_patcher.stop()
        self.alive_patcher.stop()
        self.temp_dir.cleanup()

    def test_itunes_requires_exact_artist_and_track_match(self) -> None:
        response = FakeResponse({"results": [
            {"artistName": "Radiohead", "trackName": "Different Song", "artworkUrl100": "https://img.example/wrong-100x100bb.jpg"},
            {"artistName": "Radiohead", "trackName": "No Surprises", "artworkUrl100": "https://img.example/right-100x100bb.jpg"},
        ]})
        with patch.object(covers_module.requests, "get", return_value=response) as get:
            result = find_cover("Radiohead", "No Surprises")
        self.assertEqual(result, "https://img.example/right-600x600bb.jpg")
        self.assertEqual(get.call_count, 1)

    def test_wrong_artist_or_track_is_not_accepted_or_cached(self) -> None:
        itunes = FakeResponse({"results": [{
            "artistName": "Radiohead", "trackName": "Different Song", "artworkUrl100": "https://img.example/wrong.jpg"
        }]})
        musicbrainz = FakeResponse({"recordings": [{
            "title": "No Surprises",
            "artist-credit": [{"name": "Another Artist", "joinphrase": ""}],
            "releases": [{"id": "release-id"}],
        }]})
        with patch.object(covers_module, "_itunes_cover", return_value=None), patch.object(
            covers_module.requests, "get", return_value=musicbrainz), patch.object(
            covers_module, "log_message"
        ):
            result = find_cover("Radiohead", "No Surprises")
        self.assertIsNone(result)
        self.assertNotIn(_cover_cache_key("Radiohead", "No Surprises"), COVER_CACHE)

    def test_musicbrainz_fallback_reads_front_image_metadata(self) -> None:
        itunes_us = FakeResponse({"results": []})
        itunes_gb = FakeResponse({"results": []})
        musicbrainz = FakeResponse({"recordings": [{
            "title": "No Surprises",
            "artist-credit": [{"name": "Radiohead", "joinphrase": ""}],
            "releases": [{"id": "right-release"}],
        }]})
        cover_art = FakeResponse({"images": [{
            "types": ["front"],
            "image": "https://archive.example/front.jpg",
            "thumbnails": {"500": "https://archive.example/front-500.jpg"},
        }]})
        with patch.object(
            covers_module.requests, "get", side_effect=[itunes_us, itunes_gb, musicbrainz, cover_art]
        ) as get:
            result = find_cover("Radiohead", "No Surprises")
        self.assertEqual(result, "https://archive.example/front-500.jpg")
        self.assertEqual(get.call_count, 4)
        self.assertIn("right-release", get.call_args_list[-1].args[0])

    def test_network_failures_are_not_negative_cached(self) -> None:
        with patch.object(covers_module.requests, "get", side_effect=requests.Timeout("offline")) as get, patch.object(
            covers_module, "log_message"
        ):
            first = find_cover("Artist", "Track")
            second = find_cover("Artist", "Track")
        self.assertIsNone(first)
        self.assertIsNone(second)
        self.assertEqual(get.call_count, 2)  # iTunes and MusicBrainz make requests without a Discogs token
        self.assertNotIn(_cover_cache_key("Artist", "Track"), COVER_CACHE)

    def test_successful_result_is_persisted_across_restarts(self) -> None:
        response = FakeResponse({"results": [{
            "artistName": "Beyonce", "trackName": "Halo",
            "artworkUrl100": "https://img.example/halo-100x100bb.jpg",
        }]})
        with patch.object(covers_module.requests, "get", return_value=response) as get:
            first = find_cover("Beyoncé", "Halo")
            self.assertEqual(find_cover("Beyoncé", "Halo"), first)
            self.assertEqual(get.call_count, 1)

        covers_module.COVER_CACHE.clear()
        covers_module._cache_loaded = False
        with patch.object(covers_module.requests, "get") as get:
            second = find_cover("Beyoncé", "Halo")
        self.assertEqual(second, first)
        get.assert_not_called()


    def test_artist_credit_matches_individual_artist_in_compound_apple_credit(self) -> None:
        self.assertTrue(
            covers_module._artist_matches("Bladee", "Bladee, Ecco2k, Thaiboy Digital")
        )
        self.assertTrue(covers_module._artist_matches("Bladee", "Bladee & Ecco2k"))
        self.assertFalse(covers_module._artist_matches("Blade", "Bladee"))

    def test_itunes_scatter_artist_credit_finds_bladee_scarecrows(self) -> None:
        apple_track = FakeResponse({"results": [{
            "artistName": "Bladee, Ecco2k, Thaiboy Digital",
            "trackName": "Scarecrows",
            "collectionName": "D&G",
            "artworkUrl100": "https://img.example/dg-100x100bb.jpg",
        }]})
        with patch.object(itunes_provider, "_reserve_itunes_request_slot"), patch.object(
            covers_module.requests, "get", return_value=apple_track
        ) as get:
            result = covers_module._itunes_cover("Bladee", "Scarecrows", "D&G")
        self.assertEqual(result, "https://img.example/dg-600x600bb.jpg")
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.kwargs["params"]["entity"], "song")

    def test_itunes_album_entity_fallback_when_track_search_is_empty(self) -> None:
        no_tracks = FakeResponse({"results": []})
        apple_album = FakeResponse({"results": [{
            "artistName": "Bladee, Ecco2k, Thaiboy Digital",
            "collectionName": "D&G",
            "artworkUrl100": "https://img.example/dg-album-100x100bb.jpg",
        }]})
        with patch.object(itunes_provider, "_reserve_itunes_request_slot"), patch.object(
            covers_module.requests, "get", side_effect=[no_tracks, no_tracks, apple_album]
        ) as get:
            result = covers_module._itunes_cover("Bladee", "Scarecrows", "D&G")
        self.assertEqual(result, "https://img.example/dg-album-600x600bb.jpg")
        self.assertEqual(get.call_count, 3)
        self.assertEqual(get.call_args.kwargs["params"]["entity"], "album")

    def test_discogs_requires_token_and_verifies_release_track_before_art(self) -> None:
        search_result = FakeResponse({"results": [{"id": 33317514}]})
        release_result = FakeResponse({
            "title": "D&G",
            "artists": [
                {"name": "Bladee"}, {"name": "Ecco2k"}, {"name": "Thaiboy Digital"}
            ],
            "tracklist": [{"title": "Scarecrows", "artists": [{"name": "Bladee"}]}],
            "images": [{"type": "primary", "uri": "https://i.discogs.com/dg-cover.jpg"}],
        })
        with patch.dict(os.environ, {"DISCOGS_TOKEN": "test-token"}), patch.object(
            covers_module.requests, "get", side_effect=[search_result, release_result]
        ) as get:
            result = covers_module._discogs_cover("Bladee", "Scarecrows", "D&G")
        self.assertEqual(result, "https://i.discogs.com/dg-cover.jpg")
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args_list[0].kwargs["headers"]["Authorization"], "Discogs token=test-token")
        self.assertEqual(get.call_args_list[0].kwargs["params"]["track"], "Scarecrows")
        self.assertEqual(get.call_args_list[0].kwargs["params"]["release_title"], "D&G")

        with patch.dict(os.environ, {}, clear=True), patch.object(covers_module.requests, "get") as get:
            self.assertIsNone(covers_module._discogs_cover("Bladee", "Scarecrows", "D&G"))
        get.assert_not_called()

    def test_yandex_music_requires_exact_artist_and_title_and_uses_album_cover(self) -> None:
        self.yandex_patcher.stop()
        response = FakeResponse({"result": {"tracks": {"results": [
            {
                "title": "Её больше нет",
                "artists": [{"name": "Мамин Триллер"}],
                "durationMs": 278000,
                "albums": [{
                    "title": "Демо",
                    "coverUri": "avatars.yandex.net/get-music-content/test/%%",
                }],
            },
            {
                "title": "Её больше нет",
                "artists": [{"name": "Другая группа"}],
                "durationMs": 278000,
                "albums": [{"coverUri": "avatars.yandex.net/get-music-content/wrong/%%"}],
            },
        ]}}})
        with patch.object(covers_module.requests, "get", return_value=response) as get:
            result = covers_module._yandex_music_cover(
                "Мамин Триллер", "Её больше нет", duration_seconds=278
            )
        self.assertEqual(
            result,
            "https://avatars.yandex.net/get-music-content/test/400x400",
        )
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.kwargs["params"]["type"], "track")

    def test_yandex_music_rejects_wrong_duration(self) -> None:
        self.yandex_patcher.stop()
        response = FakeResponse({"result": {"tracks": {"results": [{
            "title": "Её больше нет",
            "artists": [{"name": "Мамин Триллер"}],
            "durationMs": 180000,
            "albums": [{"coverUri": "avatars.yandex.net/get-music-content/test/%%"}],
        }]}}})
        with patch.object(covers_module.requests, "get", return_value=response):
            result = covers_module._yandex_music_cover(
                "Мамин Триллер", "Её больше нет", duration_seconds=278
            )
        self.assertIsNone(result)

    def test_yandex_cover_url_rejects_untrusted_hosts(self) -> None:
        self.assertIsNone(covers_module._yandex_cover_url("https://example.com/cover/%%"))
        self.assertEqual(
            covers_module._yandex_cover_url("avatars.mds.yandex.net/cover/%%"),
            "https://avatars.mds.yandex.net/cover/400x400",
        )

    def test_itunes_searches_gb_after_nonmatching_us_results(self) -> None:
        us = FakeResponse({"results": [{
            "artistName": "Unrelated Artist",
            "trackName": "Unrelated Track",
            "artworkUrl100": "https://img.example/wrong.jpg",
        }]})
        gb = FakeResponse({"results": [{
            "artistName": "Radiohead",
            "trackName": "No Surprises",
            "artworkUrl100": "https://img.example/right-100x100bb.jpg",
        }]})
        with patch.object(itunes_provider, "_reserve_itunes_request_slot"), patch.object(
            covers_module.requests, "get", side_effect=[us, gb]
        ) as get:
            result = covers_module._itunes_cover("Radiohead", "No Surprises")
        self.assertEqual(result, "https://img.example/right-600x600bb.jpg")
        self.assertEqual(get.call_count, 2)

    def test_cache_key_distinguishes_different_releases(self) -> None:
        first = _cover_cache_key("Artist", "Track", "Album A")
        second = _cover_cache_key("Artist", "Track", "Album B")
        self.assertNotEqual(first, second)


    def test_find_cover_passes_album_and_duration_to_yandex_before_other_sources(self) -> None:
        with patch.object(
            covers_module, "_yandex_music_cover", return_value="https://avatars.yandex.net/cover.jpg"
        ) as yandex, patch.object(covers_module, "_itunes_cover") as itunes:
            result = find_cover("Artist", "Track", album_title="Album", duration_seconds=278)
        self.assertEqual(result, "https://avatars.yandex.net/cover.jpg")
        yandex.assert_called_once_with("Artist", "Track", "Album", 278)
        itunes.assert_not_called()
        self.assertIn(_cover_cache_key("Artist", "Track", "Album"), COVER_CACHE)

    def test_legacy_two_part_cover_cache_is_readable(self) -> None:
        key = "artist\u001ftrack"
        covers_module.COVER_CACHE_PATH.write_text(
            __import__("json").dumps({key: {"url": "https://img.example/legacy.jpg", "created": time.time()}}),
            encoding="utf-8",
        )
        covers_module.COVER_CACHE.clear()
        covers_module._cache_loaded = False
        with patch.object(covers_module.requests, "get") as get:
            result = find_cover("Artist", "Track")
        self.assertEqual(result, "https://img.example/legacy.jpg")
        get.assert_not_called()

    def test_settings_round_trip_and_legacy_browser_filter_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_dir = Path(temp_dir)
            config_path = config_dir / "settings.json"
            with patch.object(settings_module, "CONFIG_DIR", config_dir), patch.object(settings_module, "CONFIG_PATH", config_path):
                config_path.write_text('{"only_browsers": true, "show_when_paused": true}', encoding="utf-8")
                loaded = settings_module.load_config()
                self.assertNotIn("only_browsers", loaded)
                expected = {"show_when_paused": True, "start_with_windows": False, "discogs_token": ""}
                settings_module.save_config(expected)
                self.assertEqual(settings_module.load_config(), expected)
                self.assertTrue(config_path.is_file())

    def test_artist_feature_credit_and_title_punctuation(self) -> None:
        self.assertTrue(_artist_matches("Artist", "Artist feat. Guest"))
        self.assertTrue(_artist_matches("Guest", "Artist feat. Guest"))
        self.assertTrue(_artist_matches("Мамин Триллер", "МаминТриллер"))
        self.assertTrue(_title_matches("Don't Stop", "Don’t Stop"))
        self.assertFalse(_title_matches("Don't Stop", "Don't Stop Now"))

    def test_saving_discogs_token_retries_cover_for_current_track(self) -> None:
        control_module = types.ModuleType("winrt.windows.media.control")
        class FakeManager:
            @classmethod
            async def request_async(cls):
                return cls()
        control_module.GlobalSystemMediaTransportControlsSessionManager = FakeManager
        for name in ("winrt", "winrt.windows", "winrt.windows.media"):
            sys.modules[name] = types.ModuleType(name)
        sys.modules["winrt.windows.media.control"] = control_module

        class FakeRPC:
            def update(self, **payload): pass
            def clear(self): pass
            def close(self): pass

        rpc = FakeRPC()
        stop_event = threading.Event()
        config = {"show_when_paused": False, "discogs_token": ""}
        track = MediaTrack(
            title="Scarecrows", artist="Bladee", source="VK", app_id="vk",
            is_paused=False, duration_seconds=156, position_seconds=4.0,
            album_title="D&G",
        )
        read_count = 0
        lookup_tokens = []

        async def fake_read(*_args, **_kwargs):
            nonlocal read_count
            read_count += 1
            if read_count == 5:
                config["discogs_token"] = "new-ui-token"
            if read_count >= 28:
                stop_event.set()
            return track

        def fake_find_cover(*_args, **kwargs):
            lookup_tokens.append(kwargs.get("discogs_token", ""))
            time.sleep(0.012)
            return None

        with patch.object(monitor_module, "read_current_media", side_effect=fake_read), patch.object(
            monitor_module, "_rpc_connect", return_value=rpc
        ), patch.object(monitor_module, "find_cover", side_effect=fake_find_cover), patch.object(
            monitor_module, "log_message"
        ), patch.object(monitor_module, "POLL_INTERVAL", 0.004), patch.object(
            monitor_module, "_rpc_thread_init", return_value=None
        ):
            asyncio.run(monitor_module.monitor_loop(config, stop_event, queue.Queue()))

        self.assertGreaterEqual(len(lookup_tokens), 2)
        self.assertEqual(lookup_tokens[0], "")
        self.assertIn("new-ui-token", lookup_tokens)

    def test_monitor_publishes_one_track_event_and_late_cover(self) -> None:
        control_module = types.ModuleType("winrt.windows.media.control")

        class FakeManager:
            @classmethod
            async def request_async(cls):
                return cls()

        control_module.GlobalSystemMediaTransportControlsSessionManager = FakeManager
        for name in ("winrt", "winrt.windows", "winrt.windows.media"):
            sys.modules[name] = types.ModuleType(name)
        sys.modules["winrt.windows.media.control"] = control_module

        class FakeRPC:
            def __init__(self):
                self.updates = []
            def update(self, **payload): self.updates.append(payload)
            def clear(self): pass
            def close(self): pass

        rpc = FakeRPC()
        stop_event = threading.Event()
        event_queue = queue.Queue()
        read_count = 0
        track = MediaTrack(
            title="Test Track", artist="Test Artist", source="Test Browser", app_id="test-browser",
            is_paused=False, duration_seconds=180, position_seconds=12.0,
        )
        refreshed_track = MediaTrack(
            title="Test Track", artist="Test Artist", source="Test Browser", app_id="test-browser",
            is_paused=False, duration_seconds=240, position_seconds=12.0,
        )

        async def fake_read_current_media(*_args, **_kwargs):
            nonlocal read_count
            read_count += 1
            if read_count >= 3:
                active = refreshed_track
            else:
                active = track
            if read_count >= 9:
                stop_event.set()
            return active

        def slow_cover_lookup(_artist, _title, **_kwargs):
            time.sleep(0.035)
            return "https://img.example/test-cover.jpg"

        with patch.object(monitor_module, "read_current_media", side_effect=fake_read_current_media), patch.object(
            monitor_module, "_rpc_connect", return_value=rpc
        ), patch.object(monitor_module, "find_cover", side_effect=slow_cover_lookup), patch.object(
            monitor_module, "log_message"
        ), patch.object(monitor_module, "POLL_INTERVAL", 0.01), patch.object(
            monitor_module, "_rpc_thread_init", return_value=None
        ):
            asyncio.run(monitor_module.monitor_loop(
                {"show_when_paused": False}, stop_event, event_queue
            ))

        emitted = []
        while not event_queue.empty():
            emitted.append(event_queue.get_nowait())
        track_events = [event for event in emitted if event[0] == "track"]
        self.assertEqual(len(track_events), 1)
        self.assertGreaterEqual(read_count, 4)
        self.assertGreaterEqual(len(rpc.updates), 2)
        self.assertNotIn("large_image", rpc.updates[0])
        self.assertEqual(rpc.updates[1]["large_image"], "https://img.example/test-cover.jpg")
        self.assertEqual(rpc.updates[1]["details"], "Test Track")
        self.assertEqual(rpc.updates[1]["state"], "Test Artist")
        # Never populate the image hover label with track metadata: some Discord
        # clients render large_text as a third visible line under title/artist.
        self.assertTrue(all("large_text" not in payload for payload in rpc.updates))
        # A late metadata refresh can alter the duration while the cover is
        # downloading. The image update must retain the exact timeline from
        # the activity already published, rather than rebuilding the end time.
        self.assertEqual(rpc.updates[1]["start"], rpc.updates[0]["start"])
        self.assertEqual(rpc.updates[1]["end"], rpc.updates[0]["end"])
        self.assertEqual(
            rpc.updates[0]["end"] - rpc.updates[0]["start"],
            180_000,
        )


    def test_monitor_uses_cached_cover_without_duplicate_hover_text(self) -> None:
        control_module = types.ModuleType("winrt.windows.media.control")

        class FakeManager:
            @classmethod
            async def request_async(cls):
                return cls()

        control_module.GlobalSystemMediaTransportControlsSessionManager = FakeManager
        for name in ("winrt", "winrt.windows", "winrt.windows.media"):
            sys.modules[name] = types.ModuleType(name)
        sys.modules["winrt.windows.media.control"] = control_module

        class FakeRPC:
            def __init__(self):
                self.updates = []
            def update(self, **payload): self.updates.append(payload)
            def clear(self): pass
            def close(self): pass

        rpc = FakeRPC()
        stop_event = threading.Event()
        track = MediaTrack(
            title="Cinderella", artist="Bladee, Ecco2k", source="VK", app_id="vk",
            is_paused=False, duration_seconds=199, position_seconds=3.0,
        )
        cover_url = "https://img.example/cinderella-cover.jpg"
        cache_key = monitor_module._cover_cache_key(track.artist, track.title, track.album_title)
        monitor_module.COVER_CACHE[cache_key] = cover_url
        read_count = 0

        async def fake_read_current_media(*_args, **_kwargs):
            nonlocal read_count
            read_count += 1
            if read_count >= 3:
                stop_event.set()
            return track

        with patch.object(monitor_module, "read_current_media", side_effect=fake_read_current_media), patch.object(
            monitor_module, "_rpc_connect", return_value=rpc
        ), patch.object(monitor_module, "find_cover") as find_cover, patch.object(
            monitor_module, "log_message"
        ), patch.object(monitor_module, "POLL_INTERVAL", 0.004), patch.object(
            monitor_module, "_rpc_thread_init", return_value=None
        ):
            asyncio.run(monitor_module.monitor_loop(
                {"show_when_paused": False}, stop_event, queue.Queue()
            ))

        self.assertEqual(len(rpc.updates), 1)
        payload = rpc.updates[0]
        self.assertEqual(payload["large_image"], cover_url)
        self.assertEqual(payload["details"], "Cinderella")
        self.assertEqual(payload["state"], "Bladee, Ecco2k")
        self.assertNotIn("large_text", payload)
        find_cover.assert_not_called()

    def test_member_list_and_card_header_show_artist_instead_of_track(self) -> None:
        control_module = types.ModuleType("winrt.windows.media.control")

        class FakeManager:
            @classmethod
            async def request_async(cls):
                return cls()

        control_module.GlobalSystemMediaTransportControlsSessionManager = FakeManager
        for name in ("winrt", "winrt.windows", "winrt.windows.media"):
            sys.modules[name] = types.ModuleType(name)
        sys.modules["winrt.windows.media.control"] = control_module

        class FakeRPC:
            def __init__(self):
                self.updates = []
            def update(self, **payload): self.updates.append(payload)
            def clear(self): pass
            def close(self): pass

        def slow_cover_lookup(*_args, **_kwargs):
            time.sleep(0.02)
            return "https://img.example/cover.jpg"

        for is_paused, card_state in ((False, "Alesana"), (True, "Пауза • Alesana")):
            with self.subTest(is_paused=is_paused):
                rpc = FakeRPC()
                stop_event = threading.Event()
                read_count = 0
                track = MediaTrack(
                    title="Congratulations, I Hate You", artist="Alesana", source="VK", app_id="vk",
                    is_paused=is_paused, duration_seconds=242, position_seconds=36.0,
                )

                async def fake_read(*_args, **_kwargs):
                    nonlocal read_count
                    read_count += 1
                    if len(rpc.updates) >= 2 or read_count >= 200:
                        stop_event.set()
                    return track

                with patch.object(monitor_module, "read_current_media", side_effect=fake_read), patch.object(
                    monitor_module, "_rpc_connect", return_value=rpc
                ), patch.object(monitor_module, "find_cover", side_effect=slow_cover_lookup), patch.object(
                    monitor_module, "log_message"
                ), patch.object(monitor_module, "POLL_INTERVAL", 0.004), patch.object(
                    monitor_module, "_rpc_thread_init", return_value=None
                ):
                    asyncio.run(monitor_module.monitor_loop(
                        {"show_when_paused": True}, stop_event, queue.Queue()
                    ))

                # The first publish and the late cover update must read the same.
                self.assertEqual(len(rpc.updates), 2)
                for payload in rpc.updates:
                    member_list_field = payload["status_display_type"].name.lower()
                    self.assertEqual(payload[member_list_field], "Alesana")
                    self.assertEqual(payload["name"], "Alesana")  # card header
                    self.assertEqual(payload["details"], "Congratulations, I Hate You")
                    self.assertEqual(payload["state"], card_state)


    def test_discogs_token_is_encrypted_in_settings_and_loaded(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_dir = Path(temp_dir)
            config_path = config_dir / "settings.json"
            with patch.object(settings_module, "CONFIG_DIR", config_dir), patch.object(
                settings_module, "CONFIG_PATH", config_path
            ), patch.object(settings_module, "protect_secret", return_value="opaque-ciphertext"), patch.object(
                settings_module, "unprotect_secret", return_value="private-token-value"
            ):
                settings_module.save_config({
                    "show_when_paused": False,
                    "start_with_windows": False,
                    "discogs_token": "private-token-value",
                })
                stored = config_path.read_text(encoding="utf-8")
                self.assertNotIn("private-token-value", stored)
                self.assertIn("discogs_token_dpapi", stored)
                self.assertEqual(settings_module.load_config()["discogs_token"], "private-token-value")

    def test_unreadable_dpapi_blob_is_preserved_when_other_settings_are_saved(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_dir = Path(temp_dir)
            config_path = config_dir / "settings.json"
            config_path.write_text(
                '{"show_when_paused": false, "discogs_token_dpapi": "opaque-existing-blob"}',
                encoding="utf-8",
            )
            with patch.object(settings_module, "CONFIG_DIR", config_dir), patch.object(
                settings_module, "CONFIG_PATH", config_path
            ), patch.object(settings_module, "unprotect_secret", side_effect=OSError("wrong Windows user")):
                loaded = settings_module.load_config()
                self.assertEqual(loaded["discogs_token"], "")
                settings_module.save_config({
                    "show_when_paused": True,
                    "start_with_windows": False,
                    "discogs_token": "",
                    "_discogs_token_dpapi_preserve": loaded["_discogs_token_dpapi_preserve"],
                })
                stored = __import__("json").loads(config_path.read_text(encoding="utf-8"))
                self.assertEqual(stored["discogs_token_dpapi"], "opaque-existing-blob")

    def test_discogs_identity_validation_uses_token_auth_header(self) -> None:
        from app.services import discogs_service
        response = FakeResponse({"username": "test-collector", "id": 123})
        with patch.object(discogs_service.requests, "get", return_value=response) as get:
            username = discogs_service.validate_discogs_token("  token-value  ")
        self.assertEqual(username, "test-collector")
        self.assertEqual(get.call_args.args[0], "https://api.discogs.com/oauth/identity")
        self.assertEqual(get.call_args.kwargs["headers"]["Authorization"], "Discogs token=token-value")
        self.assertIn("User-Agent", get.call_args.kwargs["headers"])

    def test_discogs_cover_accepts_token_from_runtime_config(self) -> None:
        search_result = FakeResponse({"results": [{"id": 33317514}]})
        release_result = FakeResponse({
            "title": "D&G",
            "artists": [{"name": "Bladee"}, {"name": "Ecco2k"}],
            "tracklist": [{"title": "Scarecrows", "artists": [{"name": "Bladee"}]}],
            "images": [{"type": "primary", "uri": "https://i.discogs.com/dg-cover.jpg"}],
        })
        with patch.dict(os.environ, {}, clear=True), patch.object(
            covers_module.requests, "get", side_effect=[search_result, release_result]
        ) as get:
            result = covers_module._discogs_cover("Bladee", "Scarecrows", "D&G", "ui-token")
        self.assertEqual(result, "https://i.discogs.com/dg-cover.jpg")
        self.assertEqual(get.call_args_list[0].kwargs["headers"]["Authorization"], "Discogs token=ui-token")

    def test_cover_provider_order_is_yandex_itunes_discogs_musicbrainz(self) -> None:
        calls: list[str] = []

        def result(name: str):
            def _call(*args, **kwargs):
                calls.append(name)
                return None
            return _call

        with patch.object(covers_module, "_yandex_music_cover", side_effect=result("Yandex Music")), patch.object(
            covers_module, "_itunes_cover", side_effect=result("iTunes")
        ), patch.object(covers_module, "_discogs_cover", side_effect=result("Discogs")), patch.object(
            covers_module, "_musicbrainz_cover", side_effect=result("MusicBrainz")
        ), patch.object(covers_module, "log_message"):
            find_cover("Artist", "Track", discogs_token="token")

        self.assertEqual(calls, ["Yandex Music", "iTunes", "Discogs", "MusicBrainz"])

    def test_find_cover_forwards_discogs_token(self) -> None:
        with patch.object(covers_module, "_yandex_music_cover", return_value=None), patch.object(
            covers_module, "_itunes_cover", return_value=None
        ), patch.object(covers_module, "_discogs_cover", return_value=None) as discogs, patch.object(
            covers_module, "_musicbrainz_cover", return_value=None
        ), patch.object(covers_module, "log_message"):
            covers_module.find_cover("Bladee", "Scarecrows", "D&G", discogs_token="saved-token")
        discogs.assert_called_once_with("Bladee", "Scarecrows", "D&G", "saved-token")


if __name__ == "__main__":
    unittest.main()
