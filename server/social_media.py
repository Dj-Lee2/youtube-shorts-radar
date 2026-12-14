"""Offline thumbnail cache; web requests never fetch arbitrary remote URLs."""
from hashlib import sha256
from pathlib import Path
import os
from urllib.request import Request, build_opener, HTTPRedirectHandler

from social import ID_RE, safe_thumbnail

MAX_BYTES = 1_500_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def filename(item):
    vid = item.get("id", "")
    if not isinstance(vid, str) or not ID_RE.fullmatch(vid):
        return None
    return sha256(vid.encode()).hexdigest() + ".jpg"


def cache_thumbnail(item, directory):
    """Download only allowlisted HTTPS JPEGs, bounded size/time, no redirects.

    Thumbnails only (never video/audio). Failure preserves prior cached image.
    Original CDN metadata remains in the DB. Run only in the offline collector.
    """
    name, url = filename(item), safe_thumbnail(item.get("thumbnail_url"))
    if not name or not url:
        return False
    try:
        request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with build_opener(NoRedirect()).open(request, timeout=8) as response:
            if response.headers.get_content_type() != "image/jpeg":
                return False
            data = response.read(MAX_BYTES + 1)
        if not 4 <= len(data) <= MAX_BYTES or not data.startswith(b"\xff\xd8\xff"):
            return False
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        temporary = directory / (name + ".tmp")
        temporary.write_bytes(data)
        os.replace(temporary, directory / name)
        return True
    except (OSError, ValueError):
        return False


def with_thumbnail(item, directory):
    if not item:
        return item
    name = filename(item)
    if name and (Path(directory) / name).is_file():
        return {**item, "thumbnail_url": "/social-thumbs/" + name}
    return item
