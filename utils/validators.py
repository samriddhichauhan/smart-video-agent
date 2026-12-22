"""Input validation helpers."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

from core.exceptions import InvalidURLError

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")

_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
}
_SHORT_HOSTS = {"youtu.be", "www.youtu.be"}
_PATH_PREFIXES = ("/shorts/", "/embed/", "/live/", "/v/")

MAX_URL_LENGTH = 2048


def extract_video_id(url: str) -> str:
    """Return the 11-character YouTube video id or raise ``InvalidURLError``."""
    if not isinstance(url, str) or not url.strip():
        raise InvalidURLError("Please enter a YouTube URL.")

    url = url.strip()
    if len(url) > MAX_URL_LENGTH:
        raise InvalidURLError("The URL is too long.")

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise InvalidURLError("The URL must start with http:// or https://.")

    host = (parsed.hostname or "").lower()
    video_id: str | None = None

    if host in _SHORT_HOSTS:
        video_id = parsed.path.lstrip("/").split("/")[0]
    elif host in _YOUTUBE_HOSTS:
        if parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [None])[0]
        else:
            for prefix in _PATH_PREFIXES:
                if parsed.path.startswith(prefix):
                    video_id = parsed.path[len(prefix):].split("/")[0]
                    break
    else:
        raise InvalidURLError("Only YouTube video URLs are supported.")

    if not video_id or not _VIDEO_ID_RE.match(video_id):
        raise InvalidURLError(
            "That doesn't look like a YouTube video URL "
            "(playlists and channels are not supported)."
        )
    return video_id


def normalize_youtube_url(url: str) -> str:
    """Validate ``url`` and return a canonical single-video URL.

    Extra query parameters (playlists, tracking ``si=`` tokens, timestamps)
    are dropped so yt-dlp only ever downloads a single video.
    """
    return f"https://www.youtube.com/watch?v={extract_video_id(url)}"


def is_youtube_url(url: str) -> bool:
    try:
        extract_video_id(url)
        return True
    except InvalidURLError:
        return False
