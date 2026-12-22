"""MusicBrainz and Cover Art Archive artwork lookup."""
from __future__ import annotations

from typing import Any

import requests

from app.infrastructure.logging import log_message
from ..common import HTTP_HEADERS
from ..cover_matching import _artist_matches, _title_matches
from .base import MUSICBRAINZ_TIMEOUT, REQUEST_TIMEOUT, _response_json

def _musicbrainz_artist_credit(recording: dict[str, Any]) -> str:
    credit = recording.get("artist-credit", [])
    if not isinstance(credit, list):
        return str(credit or "")
    parts: list[str] = []
    for entry in credit:
        if not isinstance(entry, dict):
            continue
        artist = entry.get("artist")
        artist_name = artist.get("name", "") if isinstance(artist, dict) else ""
        parts.append(str(entry.get("name") or artist_name or ""))
        parts.append(str(entry.get("joinphrase") or ""))
    return "".join(parts).strip()


def _cover_art_archive_url(release_id: str) -> str | None:
    """Resolve the release metadata and return its real front-cover image URL."""
    response = requests.get(
        f"https://coverartarchive.org/release/{release_id}",
        headers={**HTTP_HEADERS, "Accept": "application/json"},
        allow_redirects=True,
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        return None
    images = payload.get("images", [])
    if not isinstance(images, list):
        return None
    front_images = [image for image in images if isinstance(image, dict) and "front" in image.get("types", [])]
    candidates = front_images or [image for image in images if isinstance(image, dict)]
    for image in candidates:
        thumbnails = image.get("thumbnails", {})
        if isinstance(thumbnails, dict):
            for size in ("1200", "500", "large", "small"):
                candidate = thumbnails.get(size)
                if isinstance(candidate, str) and candidate.startswith("https://"):
                    return candidate
        candidate = image.get("image")
        if isinstance(candidate, str) and candidate.startswith("https://"):
            return candidate
    return None


def _musicbrainz_cover(artist: str, title: str) -> str | None:
    """Last-resort release lookup; short timeouts limit stalls on blocked networks."""
    data = _response_json(
        "https://musicbrainz.org/ws/2/recording/",
        params={
            "query": f'recording:"{title}" AND artist:"{artist}"',
            "fmt": "json",
            "limit": 10,
            "inc": "releases",
        },
        timeout=MUSICBRAINZ_TIMEOUT,
    )
    recordings = data.get("recordings", [])
    if not isinstance(recordings, list):
        return None
    release_ids: list[str] = []
    for recording in recordings:
        if not isinstance(recording, dict):
            continue
        if not (
            _title_matches(title, str(recording.get("title", "")))
            and _artist_matches(artist, _musicbrainz_artist_credit(recording))
        ):
            continue
        releases = recording.get("releases", [])
        if not isinstance(releases, list):
            continue
        for release in releases:
            if isinstance(release, dict):
                release_id = release.get("id")
                if release_id and str(release_id) not in release_ids:
                    release_ids.append(str(release_id))

    for release_id in release_ids[:3]:
        try:
            image_url = _cover_art_archive_url(release_id)
            if image_url:
                return image_url
        except (requests.RequestException, ValueError, TypeError, AttributeError) as error:
            log_message(f"Cover Art Archive failed for release {release_id}: {error!r}")
    return None


