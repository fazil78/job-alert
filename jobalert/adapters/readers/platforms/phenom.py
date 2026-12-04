"""Phenom career sites.

Config: {"base": "https://careers.acme.com/us/en"}
Source: job data embedded in {base}/search-results (phApp.ddo).
"""
import json
import re
import time

from .. import limits
from ..registry import reader
from ..text import all_words_in
from ... import http
from ....domain import Job


def _phenom_ddo(text):
    m = re.search(r"phApp\.ddo\s*=\s*(\{.*?\});\s*phApp", text, re.S)
    if not m:
        raise ValueError("Phenom page layout changed: job data not found")
    return json.loads(m.group(1))


@reader("phenom")
def read(cfg, query, company=""):
    base = cfg["base"].rstrip("/")
    jobs, frm = [], 0
    for _ in range(limits.MAX_PAGES):
        params = {"keywords": query}
        if frm:
            params["from"] = frm
        r = http.get(f"{base}/search-results", params=params)
        e = _phenom_ddo(r.text).get("eagerLoadRefineSearch") or {}
        rows = (e.get("data") or {}).get("jobs") or []
        for j in rows:
            jid = str(j.get("jobId") or j.get("reqId") or j.get("jobSeqNo"))
            jobs.append(Job(company, jid, j.get("title", ""),
                            j.get("applyUrl") or f"{base}/job/{jid}",
                            j.get("multi_location") or [j.get("location") or j.get("cityStateCountry", "")],
                            (j.get("postedDate") or j.get("dateCreated") or "")[:10],
                            j.get("descriptionTeaser") or "", str(j.get("reqId") or jid)))
        frm += len(rows)
        if not rows or frm >= (e.get("totalHits") or 0) or not any(all_words_in(j.get("title", ""), query) for j in rows):
            break
        time.sleep(limits.PAUSE)
    return jobs
