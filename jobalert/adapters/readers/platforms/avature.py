"""Avature career sites.

Config: {"base": "https://acme.avature.net/careers"}
Source: {base}/SearchJobs?search=... (HTML), paged with jobOffset.
"""
import re
import time
from html import unescape

from .. import limits
from ..registry import reader
from ..text import all_words_in
from ... import http
from ....domain import Job


@reader("avature")
def read(cfg, query, company=""):
    base = cfg["base"].rstrip("/")
    jobs, seen, offset = [], set(), 0
    for _ in range(limits.MAX_PAGES):
        params = {"search": query, "jobRecordsPerPage": 50}
        if offset:
            params["jobOffset"] = offset
        r = http.get(f"{base}/SearchJobs", params=params)
        # job links look like .../JobDetail/{slug}/{id} or .../JobDetail?jobId={id}
        rows = [(u, a or b, t) for u, a, b, t in re.findall(
            r'href="(https?://[^"]+/JobDetail(?:/[^"/?]+/(\d+)|\?jobId=(\d+))[^"]*)"[^>]*>\s*(?:<[^>]+>\s*)*([^<]{2,200})',
            r.text)]
        rows = [x for x in rows if not re.match(r"(?i)(apply|view|learn|more|details?)\b", x[2].strip())]
        new = [x for x in rows if x[1] not in seen]
        for url, jid, title in new:
            seen.add(jid)
            jobs.append(Job(company, jid, unescape(title).strip(), url, [], "", "", jid))
        # sites ignore the requested page size, so page by however many came back
        if not new or not any(all_words_in(t, query) for *_, t in new):
            break
        offset += len(rows)
        time.sleep(limits.PAUSE)
    return jobs
