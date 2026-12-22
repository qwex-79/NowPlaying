"""Tests for the log file, the single running copy and the window's lifecycle."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.infrastructure import logging as logging_module
from app.infrastructure.single_instance import SingleInstance
from app.services import settings as settings_module

PROJECT_DIR = Path(__file__).resolve().parents[1]

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from app.ui import window as window_module
except Exception as error:  # pystray raises its own errors where there is no desktop
    if os.environ.get("CI"):
        raise  # everything is installed there, so a skipped test would only hide a failure
    WINDOW_UNAVAILABLE = f"the window cannot be created here: {error}"
else:
    WINDOW_UNAVAILABLE = ""


class LogFileTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "now_playing.log"
        patcher = patch.multiple(logging_module, CONFIG_DIR=self.path.parent, LOG_PATH=self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_full_log_starts_over_and_keeps_the_previous_part(self) -> None:
        with patch.object(logging_module, "MAX_LOG_BYTES", 1000):
            for number in range(200):
                logging_module.log_message(f"запись {number}")
        files = sorted(path.name for path in self.path.parent.iterdir())
        self.assertEqual(files, ["now_playing.log", "now_playing.log.1"])
        self.assertLess(sum(path.stat().st_size for path in self.path.parent.iterdir()), 2200)
        self.assertIn("запись 199\n", self.path.read_text(encoding="utf-8"))

    def test_text_that_cannot_be_encoded_does_not_raise(self) -> None:
        logging_module.log_message("Song \ud83d")
        self.assertIn("Song ?", self.path.read_text(encoding="utf-8"))


@unittest.skipUnless(sys.platform == "win32", "needs named Windows events")
class SingleInstanceTests(unittest.TestCase):
    def test_second_copy_asks_the_first_one_to_show_its_window(self) -> None:
        name = f"Local\\NowPlaying.test-{uuid.uuid4().hex}"
        first, second = SingleInstance(name), SingleInstance(name)
        self.assertTrue(first.is_first)
        self.assertFalse(second.is_first)
        self.assertFalse(first.show_requested())
        second.request_show()
        self.assertTrue(first.show_requested())
        self.assertFalse(first.show_requested())

        first.release()
        second.release()
        self.assertFalse(first.show_requested())
        third = SingleInstance(name)
        self.addCleanup(third.release)
        self.assertTrue(third.is_first)


@unittest.skipUnless(sys.platform == "win32" and os.environ.get("CI"), "starts the real program; CI only")
class LaunchTests(unittest.TestCase):
    """Start main.py or, while a release is being built, the finished NowPlaying.exe."""

    def test_program_starts_and_a_second_launch_leaves_one_copy(self) -> None:
        exe = os.environ.get("NOWPLAYING_EXE")
        program = [str(Path(exe).resolve())] if exe else [sys.executable, "main.py"]
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        environment = {**os.environ, "LOCALAPPDATA": directory.name, "PYTHONUTF8": "1"}
        del environment["QT_QPA_PLATFORM"]  # a real window, unlike in the other tests
        log = Path(directory.name) / "NowPlaying" / "now_playing.log"

        first = subprocess.Popen([*program, "--minimized"], cwd=PROJECT_DIR, env=environment)
        self.addCleanup(first.wait)
        # With its children: the exe unpacks itself and runs as one.
        self.addCleanup(
            subprocess.run, ["taskkill", "/F", "/T", "/PID", str(first.pid)], capture_output=True
        )
        deadline = time.monotonic() + 60
        while not log.exists():  # monitoring has started and found no Discord
            self.assertIsNone(first.poll(), "the program has exited")
            self.assertLess(time.monotonic(), deadline, "monitoring did not start in time")
            time.sleep(0.1)

        second = subprocess.run(
            program, cwd=PROJECT_DIR, env=environment, capture_output=True, encoding="utf-8", timeout=60
        )
        self.assertEqual(second.returncode, 1, second.stderr)
        if not exe:  # which has no console
            self.assertIn("NowPlaying уже запущен", second.stderr)
        time.sleep(2)  # long enough to read the media sessions and to answer the second launch
        self.assertIsNone(first.poll(), "the program has exited")
        # Anything besides the missing Discord means that the program lacks something.
        messages = log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(messages), 1, messages)
        self.assertIn("DiscordNotFound", messages[0])


@unittest.skipIf(WINDOW_UNAVAILABLE, WINDOW_UNAVAILABLE)
class WindowTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config_path = Path(directory.name) / "settings.json"
        self.release_worker = threading.Event()
        self.addCleanup(self.release_worker.set)
        for patcher in (
            patch.multiple(settings_module, CONFIG_DIR=self.config_path.parent, CONFIG_PATH=self.config_path),
            patch.object(settings_module, "log_message"),
            patch.object(window_module, "pystray", MagicMock()),
            patch.object(window_module, "apply_system_acrylic", return_value=False),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.application = QApplication.instance() or QApplication([])

    def open_window(self, worker, instance=None):
        """Show the window with this function instead of the monitor and let it start."""
        patcher = patch.object(window_module, "monitor_worker", worker)
        patcher.start()
        self.addCleanup(patcher.stop)
        window = window_module.App(instance=instance)
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.timer.stop)
        window.show()
        self.process_events_until(lambda: window.worker_thread is not None)
        return window

    def process_events_until(self, condition) -> None:
        deadline = time.monotonic() + 5
        while not condition():
            self.assertLess(time.monotonic(), deadline, "the window did not react in time")
            self.application.processEvents()
            time.sleep(0.01)

    def test_reason_of_a_failed_start_stays_visible(self) -> None:
        window = self.open_window(lambda _config, _stop, events: events.put(("fatal", "Причина")))
        self.process_events_until(lambda: window.monitor_state.text() == "Мониторинг остановлен")
        self.assertEqual(window.footer_status.text(), "Причина")

    def test_saving_an_empty_field_removes_an_unreadable_token(self) -> None:
        self.config_path.write_text('{"discogs_token_dpapi": "old-blob"}', encoding="utf-8")
        with patch.object(settings_module, "unprotect_secret", side_effect=OSError("wrong Windows user")):
            window = self.open_window(lambda _config, stop, _events: stop.wait(30))
        self.addCleanup(window.stop_monitoring)
        self.assertIn("old-blob", self.config_path.read_text(encoding="utf-8"))
        window._save_discogs_token()
        window._settings_changed()
        self.assertNotIn("discogs_token_dpapi", json.loads(self.config_path.read_text(encoding="utf-8")))

    def test_second_launch_shows_the_hidden_window(self) -> None:
        instance = MagicMock()
        instance.show_requested.return_value = False
        window = self.open_window(lambda _config, stop, _events: stop.wait(30), instance)
        self.addCleanup(window.stop_monitoring)
        window.close()
        self.assertFalse(window.isVisible())
        instance.show_requested.side_effect = [True] + [False] * 1000
        self.process_events_until(window.isVisible)

    def test_exit_hides_the_window_and_does_not_wait_for_a_stuck_monitor_forever(self) -> None:
        window = self.open_window(lambda *_args: self.release_worker.wait(30))
        with patch.object(window_module, "EXIT_TIMEOUT_SECONDS", 0.2):
            window._begin_close()
            self.assertFalse(window.isVisible())
            QTimer.singleShot(5000, lambda: self.application.exit(1))
            self.assertEqual(self.application.exec(), 0)


if __name__ == "__main__":
    unittest.main()
