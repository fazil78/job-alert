"""SmartRecruiters job boards.

Config: the company slug.
Source: https://api.smartrecruiters.com/v1/companies/{slug}/postings?q=...
"""
import time

from .. import limits
from ..details import details
from ..registry import reader
from ..text import description_text
from ..us_search import us_only
from ... import http
from ....domain import Job


@reader("smartrecruiters")
def read(slug, query, company=""):
    return us_only(("smartrecruiters", slug), query, lambda q: "us", lambda country: _search(slug, query, company, country))


def _search(slug, query, company, country):
    jobs, offset = [], 0
    for _ in range(limits.MAX_PAGES):
        d = http.get(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings",
                     params={"q": query, "limit": 100, "offset": offset,
                             **({"country": country} if country else {})}).json()
        rows = d.get("content") or []
        for j in rows:
            loc = j.get("location") or {}
            jobs.append(Job(company, j["id"], j.get("name", ""), f"https://jobs.smartrecruiters.com/{slug}/{j['id']}",
                            [", ".join(x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x)],
                            (j.get("releasedDate") or "")[:10], "", j.get("refNumber") or ""))
        offset += len(rows)
        if not rows or offset >= (d.get("totalFound") or 0):
            break
        time.sleep(limits.PAUSE)
    return jobs


@details("smartrecruiters")
def fetch_details(slug, job):
    """The posting's job description, qualifications and additional information."""
    d = http.get(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{job.job_id}").json()
    sections = (d.get("jobAd") or {}).get("sections") or {}
    return "\n".join(description_text((sections.get(k) or {}).get("text"))
                     for k in ("jobDescription", "qualifications", "additionalInformation"))
