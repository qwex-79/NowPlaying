"""Strict text normalization and matching for catalogue metadata."""
from __future__ import annotations

import re
import unicodedata

from .common import clean_track_title

def _normalize_match_text(value: str) -> str:
    """Normalize punctuation and accents without loosening word matching."""
    value = unicodedata.normalize("NFKD", str(value or "")).casefold()
    value = "".join(char for char in value if not unicodedata.combining(char))
    value = re.sub(r"[^\w]+", " ", value, flags=re.UNICODE)
    return " ".join(value.split())


def _artist_matches(expected: str, actual: str) -> bool:
    """Match an artist inside a catalogue's compound artist credit.

    Apple and other catalogues sometimes return the album's complete artist
    credit for an individual track (e.g. "Bladee, Ecco2k, Thaiboy Digital")
    instead of the track-level credit ("Bladee"). Treat common credit
    separators as individual credited names while keeping whole-name matches
    strict enough to avoid substring false positives.
    """
    expected_normalized = _normalize_match_text(expected)
    actual_normalized = _normalize_match_text(actual)
    if not expected_normalized or not actual_normalized:
        return False
    if expected_normalized == actual_normalized:
        return True
    # Russian catalogues inconsistently write band names with/without spaces.
    if expected_normalized.replace(" ", "") == actual_normalized.replace(" ", ""):
        return True

    separators = re.compile(
        r"\s+(?:feat(?:uring)?|ft)\.?\s+|\s*&\s*|\s+and\s+|"
        r"\s+with\s+|\s+vs\.?\s+|[,;|/]\s*",
        flags=re.IGNORECASE,
    )
    expected_parts = {_normalize_match_text(part) for part in separators.split(expected)}
    actual_parts = {_normalize_match_text(part) for part in separators.split(actual)}
    expected_parts.discard("")
    actual_parts.discard("")
    return expected_normalized in actual_parts or actual_normalized in expected_parts


def _title_matches(expected: str, actual: str) -> bool:
    expected_normalized = _normalize_match_text(clean_track_title(expected))
    actual_normalized = _normalize_match_text(clean_track_title(actual))
    return bool(expected_normalized and expected_normalized == actual_normalized)


