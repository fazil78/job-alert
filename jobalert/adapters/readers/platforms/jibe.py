"""iCIMS Jibe career sites.

Config: {"host": "careers.acme.com"}
Source: https://{host}/api/jobs
"""
import time

from .. import limits
from ..registry import reader
from ... import http
from ....domain import Job


@reader("jibe")
def read(cfg, query, company=""):
    host = cfg["host"]
    jobs, page = [], 1
    for _ in range(limits.MAX_PAGES):
        d = http.get(f"https://{host}/api/jobs", params={"keywords": query, "page": page, "limit": 100}).json()
        rows = d.get("jobs") or []
        for x in rows:
            j = x.get("data", x)
            loc = j.get("full_location") or ", ".join(v for v in (j.get("city"), j.get("state"), j.get("country")) if v)
            jobs.append(Job(company, str(j.get("req_id") or j.get("slug")), j.get("title", ""),
                            j.get("apply_url") or f"https://{host}/jobs/{j.get('slug')}",
                            [loc] if loc else [], (j.get("posted_date") or j.get("create_date") or "")[:10],
                            j.get("description") or "", str(j.get("req_id", ""))))
        if len(jobs) >= (d.get("totalCount") or d.get("count") or 0) or not rows:
            break
        page += 1
        time.sleep(limits.PAUSE)
    return jobs
