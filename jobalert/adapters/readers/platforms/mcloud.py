"""Career sites on the m-cloud / CWS job API (e.g. Victoria's Secret, Vanguard).

Config: {"company_id": "<uuid from the page's companyName=companies/...>"}
Source: https://jobsapi-google.m-cloud.io/api/job/search
"""
import time

from .. import limits
from ..registry import reader
from ... import http
from ....domain import Job


@reader("mcloud")
def read(cfg, query, company=""):
    """Career sites on the m-cloud / CWS job API (e.g. careers.victoriassecret.com):
    {"company_id": "<uuid from the page's companyName=companies/...>"}."""
    jobs, offset = [], 0
    for _ in range(limits.MAX_PAGES):
        d = http.get("https://jobsapi-google.m-cloud.io/api/job/search", params={
            "pageSize": 50, "offset": offset, "companyName": f"companies/{cfg['company_id']}", "query": query}).json()
        rows = d.get("searchResults") or []
        for x in rows:
            j = x.get("job") or {}
            loc = ", ".join(v for v in (j.get("primary_city"), j.get("primary_state")) if v and v != "None")
            jobs.append(Job(company, str(j.get("id", "")), j.get("title", ""), j.get("url", ""),
                            [loc] if loc else [], (j.get("open_date") or "")[:10], j.get("description") or "",
                            str(j.get("ref", ""))))
        offset += len(rows)
        if not rows or offset >= (d.get("totalHits") or 0):
            break
        time.sleep(limits.PAUSE)
    return jobs
