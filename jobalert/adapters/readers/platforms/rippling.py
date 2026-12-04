"""Rippling job boards.

Config: {"slug": "acme"}
Source: https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs
"""
from ..details import details
from ..registry import reader
from ..text import any_word_in
from ..text import description_text
from ... import http
from ....domain import Job


@reader("rippling", searches=False)
def read(cfg, query, company=""):
    slug = cfg["slug"]
    d = http.get(f"https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs").json()
    return [Job(company, j["uuid"], j.get("name", ""), j.get("url", ""),
                [(j.get("workLocation") or {}).get("label", "")], "", "", j["uuid"])
            for j in d if any_word_in(j.get("name", ""), query)]


@details("rippling")
def fetch_details(cfg, job):
    d = http.get(f"https://api.rippling.com/platform/api/ats/v1/board/{cfg['slug']}/jobs/{job.job_id}").json()
    desc = d.get("description")
    if isinstance(desc, dict):        # {"company": ..., "role": ...}
        desc = " ".join(str(v) for v in desc.values())
    return description_text(desc)
