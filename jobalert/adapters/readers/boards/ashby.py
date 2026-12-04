"""Ashby job boards.

Config: the board slug.
List:        the job list embedded in the public board page https://jobs.ashbyhq.com/{slug}
             (no descriptions: ~30x smaller than the API). Falls back to the API if needed.
Description: the job's own page https://jobs.ashbyhq.com/{slug}/{id}, fetched only for new matches.
"""
import json

from ..details import details
from ..registry import reader
from ..text import all_words_in, description_text
from ... import http
from ....domain import Job

BOARD = "https://jobs.ashbyhq.com"
API = "https://api.ashbyhq.com/posting-api/job-board"


def _page_data(url):
    """The JSON the board page embeds as window.__appData."""
    html = http.get_text(url)
    marker = "window.__appData = "
    start = html.find(marker)
    if start < 0:
        raise ValueError("Ashby page layout changed: job data not found")
    data, _ = json.JSONDecoder().raw_decode(html[start + len(marker):])
    return data


def _from_board_page(slug, company):
    posts = (_page_data(f"{BOARD}/{slug}").get("jobBoard") or {}).get("jobPostings") or []
    return [Job(company, p["id"], p.get("title", ""), f"{BOARD}/{slug}/{p['id']}",
                [x for x in [p.get("locationName", "")] + [s.get("locationName", "") for s in p.get("secondaryLocations") or []] if x],
                "", "", "")
            for p in posts]


def _from_api(slug, company):
    out = []
    for j in http.get(f"{API}/{slug}").json().get("jobs") or []:
        if not j.get("isListed", True):
            continue
        locs = [j.get("location", "")] + [x.get("location", "") for x in j.get("secondaryLocations") or []]
        out.append(Job(company, j["id"], j.get("title", ""), j.get("jobUrl", ""), [x for x in locs if x],
                       (j.get("publishedAt") or "")[:10], j.get("descriptionPlain") or "", ""))
    return out


@reader("ashby", searches=False)
def read(slug, query, company=""):
    try:
        jobs = _from_board_page(slug, company)
    except (http.RequestError, ValueError):
        jobs = []
    if not jobs:
        jobs = _from_api(slug, company)
    return [j for j in jobs if all_words_in(j.title, query)]


@details("ashby")
def fetch_details(slug, job):
    """From the job's page; if the board has no public pages, from the API's full list."""
    try:
        return description_text((_page_data(job.url).get("posting") or {}).get("descriptionHtml"))
    except (http.RequestError, ValueError):
        return next((j.description for j in _from_api(slug, "") if j.job_id == job.job_id), "")
