"""Eightfold career sites.

Config: {"host": "careers.acme.com", "domain": "acme.com"}
Eightfold has two interfaces; sites answer one or the other:
    newer: https://{host}/api/pcsx/search
    older: https://{host}/api/apply/v2/jobs
search_pcsx() and search_apply_v2() are also used directly by the Microsoft and Netflix readers.
"""
import time

from .. import limits
from ..registry import reader
from ..us_search import us_only
from ... import http
from ....domain import Job
from ....domain.timeutil import date_from_timestamp


def search_pcsx(host, domain, query, company, location=None, pause=None):
    """Newer interface. Returns None if the site doesn't answer it."""
    jobs, start = [], 0
    for _ in range(limits.MAX_PAGES):
        params = {"domain": domain, "query": query, "start": start}
        if location is not None:
            params["location"] = location
        d = http.get(f"https://{host}/api/pcsx/search", params=params).json()
        pos = (d.get("data") or {}).get("positions")
        if pos is None:
            return None
        for p in pos:
            jobs.append(Job(company, str(p["id"]), p.get("name", ""), f"https://{host}/careers/job/{p['id']}",
                            p.get("standardizedLocations") or p.get("locations") or [],
                            date_from_timestamp(p.get("postedTs")), "", str(p.get("displayJobId", ""))))
        if len(pos) < 10:
            break
        start += len(pos)
        time.sleep(limits.PAUSE if pause is None else pause)
    return jobs


def search_apply_v2(host, domain, query, company, location=None):
    """Older interface."""
    jobs, start = [], 0
    for _ in range(limits.MAX_PAGES):
        params = {"domain": domain, "query": query, "start": start, "num": 50}
        if location is not None:
            params["location"] = location
        d = http.get(f"https://{host}/api/apply/v2/jobs", params=params).json()
        pos = d.get("positions") or []
        for p in pos:
            jobs.append(Job(company, str(p["id"]), p.get("name", ""),
                            p.get("canonicalPositionUrl") or f"https://{host}/careers?pid={p['id']}",
                            p.get("locations") or [p.get("location", "")], date_from_timestamp(p.get("t_create")),
                            p.get("job_description") or "", p.get("display_job_id", "")))
        start += len(pos)
        if not pos or start >= d.get("count", 0):
            break
        time.sleep(limits.PAUSE)
    return jobs


@reader("eightfold")
def read(cfg, query, company=""):
    return us_only(("eightfold", cfg["host"]), query, lambda q: "United States",
                   lambda place: _search(cfg["host"], cfg["domain"], query, company, place))


def _search(host, domain, query, company, place):
    try:
        jobs = search_pcsx(host, domain, query, company, place)
    except (http.RequestError, ValueError):
        jobs = None
    return jobs if jobs is not None else search_apply_v2(host, domain, query, company, place)
