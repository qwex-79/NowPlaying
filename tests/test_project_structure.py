"""Guardrails for the first public release's source layout."""
from __future__ import annotations

import unittest
from pathlib import Path

from app.version import __version__

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class ProjectStructureTests(unittest.TestCase):
    def test_release_version_has_one_source_of_truth(self) -> None:
        self.assertEqual(__version__, "1.0.0")
        self.assertTrue((PROJECT_ROOT / "app" / "version.py").is_file())
        self.assertFalse((PROJECT_ROOT / "VERSION").exists())

    def test_legacy_root_wrappers_and_internal_checklist_are_removed(self) -> None:
        self.assertFalse((PROJECT_ROOT / "ui.py").exists())
        self.assertFalse((PROJECT_ROOT / "now_playing.py").exists())
        self.assertFalse((PROJECT_ROOT / "RELEASE_CHECKLIST.md").exists())

    def test_cover_lookup_has_separate_matching_and_provider_layers(self) -> None:
        core = PROJECT_ROOT / "app" / "core"
        self.assertTrue((core / "covers.py").is_file())
        self.assertTrue((core / "cover_matching.py").is_file())
        providers = core / "cover_providers"
        for module in ("base.py", "itunes.py", "yandex.py", "discogs.py", "musicbrainz.py"):
            with self.subTest(module=module):
                self.assertTrue((providers / module).is_file())
        provider_modules = {path.name for path in providers.glob("*.py") if path.name != "__init__.py"}
        self.assertEqual(provider_modules, {"base.py", "itunes.py", "yandex.py", "discogs.py", "musicbrainz.py"})

    def test_ui_layout_is_separated_from_window_lifecycle(self) -> None:
        ui = PROJECT_ROOT / "app" / "ui"
        for module in ("window.py", "window_layout.py", "widgets.py", "theme.py"):
            with self.subTest(module=module):
                self.assertTrue((ui / module).is_file())


if __name__ == "__main__":
    unittest.main()
