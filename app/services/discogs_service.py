"""Small Discogs API helpers used by the settings UI and cover provider."""
from __future__ import annotations

from typing import Any
import requests

from app.version import __version__

DISCOGS_IDENTITY_URL = "https://api.discogs.com/oauth/identity"
DISCOGS_USER_AGENT = f"NowPlaying/{__version__} (Windows desktop utility)"


def discogs_headers(token: str) -> dict[str, str]:
    token = token.strip()
    if not token:
        raise ValueError("Введите personal access token Discogs.")
    return {
        "User-Agent": DISCOGS_USER_AGENT,
        "Authorization": f"Discogs token={token}",
        "Accept": "application/vnd.discogs.v2+json",
    }


def validate_discogs_token(token: str) -> str:
    """Validate a personal token against Discogs identity; return username."""
    response = requests.get(
        DISCOGS_IDENTITY_URL,
        headers=discogs_headers(token),
        timeout=(3.0, 5.0),
    )
    response.raise_for_status()
    payload: Any = response.json()
    if not isinstance(payload, dict) or not payload.get("username"):
        raise ValueError("Discogs вернул неожиданный ответ identity.")
    return str(payload["username"])
