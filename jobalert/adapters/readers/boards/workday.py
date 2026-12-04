"""Workday job boards.

Config: "tenant/wdN/site", e.g. "salesforce/wd12/External_Career_Site".
Source: POST https://{tenant}.{wdN}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs
"""
import re
import time

from .. import limits
from ..details import details
from ..registry import reader
from ..text import description_text
from ... import http
from ....domain import Job


def locations_of(text, path):
    """Workday's list sometimes gives no location, or only "5 Locations". The job's address
    carries its (first) location: /job/Washington---Seattle/... -> "Washington, Seattle"."""
    out = [text] if text and not re.fullmatch(r"\d+ Locations?", text.strip()) else []
    m = re.match(r"/job/([^/]+)/", path or "")
    if m and not out:
        out.append(m.group(1).replace("---", ", ").replace("-", " "))
    return out or ([text] if text else [])


@reader("workday")
def read(slug, query, company=""):
    tenant, wd, site = slug.split("/")
    base = f"https://{tenant}.{wd}.myworkdayjobs.com"
    jobs, offset = [], 0
    for _ in range(limits.MAX_PAGES):
        d = http.get(f"{base}/wday/cxs/{tenant}/{site}/jobs", method="POST",
                 json={"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": query}).json()
        rows = d.get("jobPostings") or []
        for j in rows:
            path = j.get("externalPath", "")
            jid = (j.get("bulletFields") or [path.rsplit("_", 1)[-1]])[0]
            jobs.append(Job(company, jid, j.get("title", ""), f"{base}/en-US/{site}{path}",
                            locations_of(j.get("locationsText", ""), path), j.get("postedOn", ""), "", jid))
        offset += len(rows)
        if not rows or offset >= (d.get("total") or 0):
            break
        time.sleep(limits.PAUSE)
    return jobs


@details("workday")
def fetch_details(config, job):
    """Workday's list has no description; the job's own API address does.
    job.url is https://{tenant}.{wdN}.myworkdayjobs.com/en-US/{site}{path}"""
    base, _, rest = job.url.partition("/en-US/")
    site, _, path = rest.partition("/")
    tenant = base.split("//", 1)[1].split(".", 1)[0]
    d = http.get(f"{base}/wday/cxs/{tenant}/{site}/{path}").json()
    return description_text((d.get("jobPostingInfo") or {}).get("jobDescription", ""))
