"""Taleo Enterprise career sections.

Config: {"host": "acme.taleo.net", "section": "ex", "portal": "101430233"}
Source: https://{host}/careersection/rest/jobboard/searchjobs
"""
import re
import time
from html import unescape
from urllib.parse import unquote

from .. import limits
from ..details import details, page_text
from ..registry import reader
from ... import http
from ....domain import Job


@reader("taleo")
def read(cfg, query, company=""):
    host, sec = cfg["host"], cfg["section"]
    jobs = []
    for page in range(1, limits.MAX_PAGES + 1):
        body = {"multilineEnabled": False, "pageNo": page,
                "sortingSelection": {"sortBySelectionParam": "3", "ascendingSortingOrder": "false"},
                "fieldData": {"fields": {"KEYWORD": query, "LOCATION": ""}, "valid": True},
                "filterSelectionParam": {"searchFilterSelections": []},
                "advancedSearchFiltersSelectionParam": {"searchFilterSelections": []}}
        d = http.get(f"https://{host}/careersection/rest/jobboard/searchjobs", method="POST", json=body,
                 params={"lang": "en", "portal": cfg["portal"]}, headers={"tz": "GMT-05:00"}).json()
        rows = d.get("requisitionList") or []
        for r in rows:
            col = r.get("column") or []
            jid = str(r.get("jobId", ""))
            loc = col[1].strip('[]"') if len(col) > 1 else ""
            jobs.append(Job(company, jid, col[0] if col else "",
                            f"https://{host}/careersection/{sec}/jobdetail.ftl?job={r.get('contestNo', jid)}",
                            [loc] if loc else [], "", "", str(r.get("contestNo", ""))))
        paging = d.get("pagingData") or {}
        if not rows or page * (paging.get("pageSize") or 25) >= (paging.get("totalCount") or 0):
            break
        time.sleep(limits.PAUSE)
    return jobs


@details("taleo")
def fetch_details(cfg, job):
    """The job page keeps the description URL-encoded in a hidden "initialHistory" field
    whose parts are separated by "!*!"; the longest part is the description."""
    html = http.get_text(job.url)
    m = re.search(r'(?:id|name)="initialHistory"[^>]*value="([^"]*)"', html)
    if not m:
        return page_text(html)
    return page_text(unquote(max(unescape(m.group(1)).split("!*!"), key=len)))
