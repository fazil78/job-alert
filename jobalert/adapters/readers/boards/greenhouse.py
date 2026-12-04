"""Greenhouse job boards.

Config: the board slug, e.g. "stripe".
List:        https://boards-api.greenhouse.io/v1/boards/{slug}/jobs   (no descriptions: ~12x smaller)
Description: https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{id}, fetched only for new matches.
"""
from ..details import details
from ..registry import reader
from ..text import all_words_in, description_text
from ... import http
from ....domain import Job

API = "https://boards-api.greenhouse.io/v1/boards"


@reader("greenhouse", searches=False)
def read(slug, query, company=""):
    d = http.get(f"{API}/{slug}/jobs").json()
    return [Job(company, str(j["id"]), j.get("title", ""), j.get("absolute_url", ""),
                [(j.get("location") or {}).get("name", "")], (j.get("first_published") or j.get("updated_at") or "")[:10],
                "", str(j.get("requisition_id") or ""))
            for j in d.get("jobs") or [] if all_words_in(j.get("title", ""), query)]


@details("greenhouse")
def fetch_details(slug, job):
    return description_text(http.get(f"{API}/{slug}/jobs/{job.job_id}").json().get("content"))
