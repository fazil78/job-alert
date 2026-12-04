"""Radancy (TalentBrew) career sites.

Config: {"host": "jobs.acme.com", "results_module": ..., "filters_module": ...}
Source: https://{host}/search-jobs/results (JSON holding the result list as HTML).
The module names are optional; some sites (e.g. Spectrum) use their own.
"""
import re
import time
from html import unescape

from .. import limits
from ..registry import reader
from ..text import all_words_in
from ... import http
from ....domain import Job


@reader("radancy")
def read(cfg, query, company=""):
    host = cfg["host"]
    jobs, seen, page = [], set(), 1
    for _ in range(limits.MAX_PAGES):
        d = http.get(f"https://{host}/search-jobs/results", headers={"X-Requested-With": "XMLHttpRequest"}, params={
            "ActiveFacetID": 0, "CurrentPage": page, "RecordsPerPage": 100, "Keywords": query,
            "SearchResultsModuleName": cfg.get("results_module", "Search Results"),
            "SearchFiltersModuleName": cfg.get("filters_module", "Search Filters"),
            "SortCriteria": 0, "SortDirection": 0, "SearchType": 5}).json()
        html = d.get("results") or ""
        rows = []
        for path, loc, _org, jid, inner in re.findall(
                r'href="(/job/([^/"]+)/[^"]+/(\d+)/(\d+))"[^>]*>(.*?)</a>', html, re.S):
            # the title is in an <h2>/<h3> inside the link on most sites, else the link's first text
            h = re.search(r"<h[234][^>]*>(.*?)</h[234]>", inner, re.S)
            text = re.sub(r"<[^>]+>", " ", h.group(1) if h else inner)
            title = re.sub(r"\s+", " ", text).strip() if h else (re.findall(r">\s*([^<]{2,200}?)\s*<", ">" + inner + "<") or [""])[0]
            rows.append((path, loc, _org, jid, title))
        new = [x for x in rows if x[3] not in seen and x[4]]
        for path, loc, _org, jid, title in new:
            seen.add(jid)
            jobs.append(Job(company, jid, unescape(title).strip(), f"https://{host}{path}",
                            [loc.replace("-", " ").title()], "", "", jid))
        pages = re.findall(r'data-total-pages="(\d+)"', html)
        if not new or page >= int(pages[0] if pages else 1) or not any(all_words_in(t, query) for *_, t in new):
            break
        page += 1
        time.sleep(limits.PAUSE)
    return jobs
