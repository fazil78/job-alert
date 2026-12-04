"""Paradox career sites (e.g. careers.fedex.com).

Config: {"base": "https://careers.acme.com"}
Source: server-rendered lists at {base}/jobs and {base}/jobs/page/{n}?keyword=...
"""
import re
import time
from html import unescape

from .. import limits
from ..registry import reader
from ... import http
from ....domain import Job


@reader("paradox")
def read(cfg, query, company=""):
    """Paradox career sites (e.g. careers.fedex.com): server-rendered job lists,
    {base}/jobs/page/{n}?keyword=..., job links look like /{slug}/job/{id}."""
    base = cfg["base"].rstrip("/")
    jobs, seen = [], set()
    for page in range(1, limits.MAX_PAGES + 1):
        url = f"{base}/jobs" if page == 1 else f"{base}/jobs/page/{page}"
        r = http.get(url, params={"keyword": query} if query else None)
        rows = re.findall(r'href="(/[^"]+/job/([A-Za-z0-9-]+))"[^>]*>\s*(?:<[^>]+>\s*)*([^<]{2,200})', r.text)
        added = 0
        for path, jid, title in rows:
            title = unescape(title).strip()
            if jid in seen or re.match(r"(?i)(view|apply|learn|see)\b", title):
                continue
            seen.add(jid)
            added += 1
            jobs.append(Job(company, jid, title, base + path, [], "", "", jid))
        if not added:
            break
        time.sleep(limits.PAUSE)
    return jobs
