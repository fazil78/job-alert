"""
The one place the app makes web requests (NFR3 polite fetching).

Every reader calls get() / get_text(), so timeouts, the user agent and retry rules are
set here once (how fast a site is asked after a 429: pace.py). TIMEOUT is a module setting tools may adjust.
"""
import gzip
import time

import requests

from . import pace
from ..domain.errors import RateLimited

USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
HEADERS = {"User-Agent": USER_AGENT}
TIMEOUT = 30          # seconds per request
RETRIES = 3           # extra attempts after a 429 (too many requests)

RequestError = requests.RequestException

__all__ = ["get", "get_text", "reachable", "failure_kind", "RequestError", "RateLimited"]




def get(url, *, method="GET", headers=None, **kwargs):
    """Make a request; on 429 wait (as the site asks, capped), slow down and retry. Raises on HTTP errors."""
    site = pace.of(url)
    for attempt in range(RETRIES + 1):
        if not site.turn():
            break
        asked_at = time.monotonic()
        r = requests.request(method, url, headers={**HEADERS, **(headers or {})}, timeout=TIMEOUT, **kwargs)
        if r.status_code != 429:
            site.answered()
            r.raise_for_status()
            return r
        wait = r.headers.get("Retry-After", "")
        site.refused(asked_at, int(wait) if wait.isdigit() else 0)      # it may also be a date: the usual wait then
    raise RateLimited(f"429 too many requests: {url}")


def reachable(url, timeout=5):
    """True if the address answers at all (any status). Used for the internet check."""
    try:
        requests.head(url, headers=HEADERS, timeout=timeout, allow_redirects=False)
        return True
    except requests.RequestException:
        return False


def failure_kind(error):
    """Why reading a site failed, as a short code (Activity turns it into words)."""
    if isinstance(error, requests.HTTPError) and error.response is not None:
        code = error.response.status_code
        return "down" if code >= 500 else "gone" if code in (404, 410) else "refused"
    if isinstance(error, requests.Timeout):
        return "slow"
    if isinstance(error, (requests.ConnectionError, requests.exceptions.ChunkedEncodingError)):
        return "connection"
    return "unexpected"       # it answered, but not with a list of jobs (a maintenance page, a redesign)


def get_text(url, **kwargs):
    """GET a page and return its text, unzipping gzip bodies (some sitemaps are .gz)."""
    body = get(url, **kwargs).content
    if body[:2] == b"\x1f\x8b":
        body = gzip.decompress(body)
    return body.decode("utf-8", "replace")
