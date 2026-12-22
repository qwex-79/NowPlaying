"""Artwork catalogue adapters used by the cover lookup orchestrator."""
from .discogs import _discogs_cover
from .itunes import _itunes_cover, _reserve_itunes_request_slot
from .musicbrainz import (
    _cover_art_archive_url, _musicbrainz_artist_credit, _musicbrainz_cover,
)
from .yandex import _yandex_cover_url, _yandex_music_cover

__all__ = [
    "_cover_art_archive_url", "_discogs_cover", "_itunes_cover",
    "_musicbrainz_artist_credit", "_musicbrainz_cover",
    "_reserve_itunes_request_slot", "_yandex_cover_url", "_yandex_music_cover",
]
