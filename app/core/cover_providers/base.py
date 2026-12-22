"""Shared HTTP settings for cover catalogue adapters."""
from __future__ import annotations

from typing import Any

import requests

from ..common import HTTP_HEADERS

REQUEST_TIMEOUT = (2.0, 3.0)
MUSICBRAINZ_TIMEOUT = (1.5, 2.5)
ITUNES_STOREFRONTS = ("us", "gb")
YANDEX_COVER_HOSTS = {"avatars.yandex.net", "avatars.mds.yandex.net"}

def _response_json(url: str, *, params: dict[str, Any] | None = None,
                   timeout: tuple[float, float] = REQUEST_TIMEOUT,
                   headers: dict[str, str] | None = None) -> dict[str, Any]:
    response = requests.get(
        url,
        params=params,
        headers=headers or HTTP_HEADERS,
        timeout=timeout,
    )
    response.raise_for_status()
    data = response.json()
    return data if isinstance(data, dict) else {}


