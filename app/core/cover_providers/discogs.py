"""Discogs release/track verification adapter."""
from __future__ import annotations

import os
from typing import Any

import requests

from app.services.discogs_service import discogs_headers
from ..common import HTTP_HEADERS
from ..cover_matching import _artist_matches, _normalize_match_text, _title_matches
from .base import REQUEST_TIMEOUT

def _discogs_cover(artist: str, title: str, album_title: str = "", token: str = "") -> str | None:
    """Look up a verified release in Discogs when the user supplied a token.

    Discogs requires an account token. The UI supplies it from the encrypted
    per-user settings; DISCOGS_TOKEN remains as a command-line fallback.
    Candidate releases are checked against both the release title and tracklist
    before any image URL is accepted.
    """
    token = (token or os.environ.get("DISCOGS_TOKEN", "")).strip()
    if not token:
        return None

    headers = {**HTTP_HEADERS, **discogs_headers(token)}
    params: dict[str, Any] = {
        "type": "release",
        "artist": artist,
        "track": title,
        "per_page": 20,
        "page": 1,
    }
    if album_title.strip():
        params["release_title"] = album_title.strip()

    response = requests.get(
        "https://api.discogs.com/database/search",
        params=params,
        headers=headers,
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    results = payload.get("results", []) if isinstance(payload, dict) else []
    if not isinstance(results, list):
        return None

    album_normalized = _normalize_match_text(album_title)
    for result in results[:12]:
        if not isinstance(result, dict) or not result.get("id"):
            continue
        release_response = requests.get(
            f"https://api.discogs.com/releases/{int(result['id'])}",
            headers=headers,
            timeout=REQUEST_TIMEOUT,
        )
        release_response.raise_for_status()
        release = release_response.json()
        if not isinstance(release, dict):
            continue

        release_title = str(release.get("title", "") or "")
        if album_normalized and _normalize_match_text(release_title) != album_normalized:
            continue
        release_artists = release.get("artists", [])
        if not isinstance(release_artists, list):
            release_artists = []
        release_artist_names = [
            str(value.get("name", "") or "") for value in release_artists if isinstance(value, dict)
        ]
        if not any(_artist_matches(artist, value) for value in release_artist_names):
            continue

        tracklist = release.get("tracklist", [])
        if not isinstance(tracklist, list):
            continue
        matching_track = None
        for track in tracklist:
            if isinstance(track, dict) and _title_matches(title, str(track.get("title", ""))):
                matching_track = track
                break
        if matching_track is None:
            continue

        credited_artists = matching_track.get("artists", [])
        if isinstance(credited_artists, list) and credited_artists:
            track_artist_names = [
                str(value.get("name", "") or "") for value in credited_artists if isinstance(value, dict)
            ]
            if track_artist_names and not any(_artist_matches(artist, value) for value in track_artist_names):
                continue

        images = release.get("images", [])
        if not isinstance(images, list):
            continue
        images.sort(key=lambda image: 0 if isinstance(image, dict) and image.get("type") == "primary" else 1)
        for image in images:
            if not isinstance(image, dict):
                continue
            candidate = str(image.get("uri", "") or image.get("resource_url", "") or "").strip()
            if candidate.startswith("https://"):
                return candidate
    return None

