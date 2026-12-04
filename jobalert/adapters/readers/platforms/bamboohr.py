"""BambooHR job boards.

Config: {"slug": "acme"}
Source: https://{slug}.bamboohr.com/careers/list
"""
from ..details import details
from ..registry import reader
from ..text import any_word_in
from ..text import description_text
from ... import http
from ....domain import Job


@reader("bamboohr", searches=False)
def read(cfg, query, company=""):
    slug = cfg["slug"]
    d = http.get(f"https://{slug}.bamboohr.com/careers/list").json()
    out = []
    for j in d.get("result") or []:
        loc = j.get("location") or {}
        out.append(Job(company, str(j["id"]), j.get("jobOpeningName", ""), f"https://{slug}.bamboohr.com/careers/{j['id']}",
                       [", ".join(x for x in (loc.get("city"), loc.get("state")) if x)], "", "", str(j["id"])))
    return [j for j in out if any_word_in(j.title, query)]


@details("bamboohr")
def fetch_details(cfg, job):
    d = http.get(f"https://{cfg['slug']}.bamboohr.com/careers/{job.job_id}/detail").json()
    return description_text(((d.get("result") or {}).get("jobOpening") or {}).get("description"))
