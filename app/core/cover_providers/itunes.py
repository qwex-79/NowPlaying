"""Apple iTunes Search adapter and process-wide request pacing."""
from __future__ import annotations

import threading
import time


from ..cover_matching import _artist_matches, _normalize_match_text, _title_matches
from .base import ITUNES_STOREFRONTS, _response_json

_itunes_request_lock = threading.Lock()
_itunes_last_request = 0.0
ITUNES_MIN_INTERVAL_SECONDS = 3.1  # Apple documents approximately 20 calls/minute.

def _reserve_itunes_request_slot() -> None:
    """Keep a single installation below Apple's documented approximate rate."""
    global _itunes_last_request
    with _itunes_request_lock:
        elapsed = time.monotonic() - _itunes_last_request
        delay = ITUNES_MIN_INTERVAL_SECONDS - elapsed
        if delay > 0:
            time.sleep(delay)
        _itunes_last_request = time.monotonic()


def _itunes_cover(artist: str, title: str, album_title: str = "") -> str | None:
    """Resolve track artwork first, then fall back to the exact Apple album.

    The album fallback matters for catalogues where Apple's track Search result
    is sparse or carries a compound album-artist credit. A matching album is a
    valid source of the same album artwork even when the track result is absent.
    """
    song_candidates: list[tuple[int, str]] = []
    album_normalized = _normalize_match_text(album_title)

    # Search the song entity on both storefronts. Keep valid track matches even
    # when their album differs; an exact album match receives priority below.
    for storefront in ITUNES_STOREFRONTS:
        _reserve_itunes_request_slot()
        data = _response_json(
            "https://itunes.apple.com/search",
            params={
                "term": f"{artist} {title}",
                "entity": "song",
                "limit": 50,
                "country": storefront,
            },
        )
        results = data.get("results", [])
        if not isinstance(results, list):
            continue
        for item in results:
            if not isinstance(item, dict):
                continue
            found_artist = str(item.get("artistName", "") or "").strip()
            found_title = str(item.get("trackName", "") or "").strip()
            artwork = str(item.get("artworkUrl100", "") or item.get("artworkUrl60", "") or "").strip()
            if not artwork or not _artist_matches(artist, found_artist) or not _title_matches(title, found_title):
                continue
            collection_name = str(item.get("collectionName", "") or "")
            collection_matches = bool(album_normalized) and (
                _normalize_match_text(collection_name) == album_normalized
            )
            url = artwork.replace("100x100bb", "600x600bb").replace("60x60bb", "600x600bb")
            song_candidates.append((2 if collection_matches else 1, url))
            if collection_matches or not album_normalized:
                return url

    # If GSMTC provides an album title, ask Apple for the album explicitly.
    # The track Search API is not a substitute for searching the album entity.
    if album_normalized:
        for storefront in ITUNES_STOREFRONTS:
            _reserve_itunes_request_slot()
            data = _response_json(
                "https://itunes.apple.com/search",
                params={
                    "term": f"{artist} {album_title}",
                    "entity": "album",
                    "limit": 50,
                    "country": storefront,
                },
            )
            results = data.get("results", [])
            if not isinstance(results, list):
                continue
            for item in results:
                if not isinstance(item, dict):
                    continue
                found_album = str(item.get("collectionName", "") or "").strip()
                found_artist = str(item.get("artistName", "") or "").strip()
                artwork = str(item.get("artworkUrl100", "") or item.get("artworkUrl60", "") or "").strip()
                if (
                    artwork
                    and _normalize_match_text(found_album) == album_normalized
                    and _artist_matches(artist, found_artist)
                ):
                    return artwork.replace("100x100bb", "600x600bb").replace("60x60bb", "600x600bb")

    # If the current Windows source doesn't expose its album metadata, or the
    # requested edition is absent, a verified exact track match is still safer
    # than reporting a miss. Exact-album matches above always take precedence.
    if song_candidates:
        song_candidates.sort(key=lambda entry: entry[0], reverse=True)
        return song_candidates[0][1]
    return None


