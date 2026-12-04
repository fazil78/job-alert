"""Google careers.

Source: job data embedded in google.com/about/careers/applications/jobs/results (ds:1)
"""
import json
import re
import time

from .. import limits
from ..registry import reader
from ..text import all_words_in
from ... import http
from ....domain import Job


def search(query, location="United States"):
    jobs = []
    for page in range(1, limits.MAX_PAGES + 1):
        r = http.get("https://www.google.com/about/careers/applications/jobs/results",
                 params={"q": query, "location": location, "page": page})
        m = re.search(r"AF_initDataCallback\(\{key: 'ds:1'.*?data:(.*?), sideChannel", r.text, re.S)
        if not m:
            raise ValueError("Google careers page layout changed: job data not found")
        d = json.loads(m.group(1))
        rows = d[0] or []
        for j in rows:
            jid, title = str(j[0]), j[1]
            locs = [loc[0] for loc in (j[9] or []) if loc]
            desc = " ".join(x[1] for x in (j[3], j[4], j[10]) if isinstance(x, list) and len(x) > 1 and x[1])
            jobs.append(Job("Google", jid, title,
                            f"https://www.google.com/about/careers/applications/jobs/results/{jid}",
                            locs, "", desc, jid))
        total = d[2] if len(d) > 2 and isinstance(d[2], int) else 0
        if not rows or page * len(rows) >= total or not any(all_words_in(j[1], query) for j in rows):
            break
        time.sleep(limits.PAUSE)
    return jobs


@reader("employer:google")
def read(config, query, company=""):
    return search(query)
