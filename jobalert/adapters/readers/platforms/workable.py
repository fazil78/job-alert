"""Workable job boards.

Config: {"slug": "acme"}  (the account name or number)
Source: https://apply.workable.com/api/v1/widget/accounts/{slug} (the search API rate-limits hard).
"""
from ..details import details
from ..registry import reader
from ..text import any_word_in
from ..text import description_text
from ... import http
from ....domain import Job


@reader("workable", searches=False)
def read(cfg, query, company=""):
    slug = cfg["slug"]
    d = http.get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}").json()
    out = []
    for j in d.get("jobs") or []:
        if not any_word_in(j.get("title", ""), query):
            continue
        loc = ", ".join(x for x in (j.get("city"), j.get("state"), j.get("country")) if x)
        out.append(Job(company, str(j.get("shortcode")), j.get("title", ""), j.get("url") or j.get("shortlink", ""),
                       [loc] if loc else [], (j.get("published_on") or "")[:10], "", str(j.get("shortcode", ""))))
    return out


@details("workable")
def fetch_details(cfg, job):
    d = http.get(f"https://apply.workable.com/api/v2/accounts/{cfg['slug']}/jobs/{job.job_id}").json()
    return "\n".join(description_text(d.get(k)) for k in ("description", "requirements", "benefits"))
