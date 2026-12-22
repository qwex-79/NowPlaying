"""Yandex Music catalogue adapter and artwork URL validation."""
from __future__ import annotations

from ..cover_matching import _artist_matches, _normalize_match_text, _title_matches
from .base import REQUEST_TIMEOUT, YANDEX_COVER_HOSTS, _response_json

def _yandex_cover_url(cover_uri: str) -> str | None:
    """Accept only Yandex's public artwork CDN, never arbitrary result URLs."""
    from urllib.parse import urlsplit

    value = str(cover_uri or "").strip()
    if not value:
        return None
    value = value.replace("%25%25", "%%")
    if value.startswith("//"):
        value = "https:" + value
    elif not value.startswith(("https://", "http://")):
        value = "https://" + value.lstrip("/")
    parsed = urlsplit(value)
    if parsed.scheme != "https" or parsed.hostname not in YANDEX_COVER_HOSTS:
        return None
    path = parsed.path.replace("%%", "400x400")
    return parsed._replace(path=path, query="", fragment="").geturl()


def _yandex_music_cover(
    artist: str,
    title: str,
    album_title: str = "",
    duration_seconds: int = 0,
) -> str | None:
    """Search Yandex's public catalogue, preferring exact artist/title/album/duration matches.

    The search endpoint is unofficial and can change. It is a best-effort,
    no-token catalogue source; provider cooldown handles access failures.
    """
    data = _response_json(
        "https://api.music.yandex.net/search",
        params={
            "text": " ".join(part for part in (artist, title, album_title) if part.strip()),
            "type": "track",
            "page": 0,
            "nocorrect": "true",
        },
        timeout=REQUEST_TIMEOUT,
    )
    result = data.get("result", {})
    track_block = result.get("tracks", {}) if isinstance(result, dict) else {}
    candidates = track_block.get("results", []) if isinstance(track_block, dict) else []
    if not isinstance(candidates, list):
        return None

    ranked: list[tuple[float, str]] = []
    for item in candidates:
        if not isinstance(item, dict):
            continue
        found_title = str(item.get("title", "") or "").strip()
        if not _title_matches(title, found_title):
            continue
        found_artists = item.get("artists", [])
        if not isinstance(found_artists, list):
            continue
        artist_names = [str(value.get("name", "") or "") for value in found_artists if isinstance(value, dict)]
        if not any(_artist_matches(artist, name) for name in artist_names):
            continue

        found_duration = item.get("durationMs")
        duration_score = 0.0
        if duration_seconds > 0 and isinstance(found_duration, (int, float)) and found_duration > 0:
            difference = abs(float(found_duration) / 1000.0 - duration_seconds)
            tolerance = max(15.0, duration_seconds * 0.05)
            if difference > tolerance:
                continue
            duration_score = 2.0 - min(2.0, difference / tolerance * 2.0)

        albums = item.get("albums", [])
        if not isinstance(albums, list):
            albums = []
        album_score = 0.0
        if album_title.strip():
            matching_albums = [
                album for album in albums
                if isinstance(album, dict) and _title_matches(album_title, str(album.get("title", "")))
            ]
            if matching_albums:
                albums = matching_albums + [album for album in albums if album not in matching_albums]
                album_score = 3.0

        artwork = _yandex_cover_url(str(item.get("coverUri", "") or ""))
        if not artwork:
            for album in albums:
                if isinstance(album, dict):
                    artwork = _yandex_cover_url(str(album.get("coverUri", "") or ""))
                    if artwork:
                        break
        if not artwork:
            continue
        ranked.append((4.0 + duration_score + album_score, artwork))

    if not ranked:
        return None
    ranked.sort(key=lambda entry: entry[0], reverse=True)
    return ranked[0][1]



