"""Where a job is and when it was posted, read from the job itself, for job lists that don't say
(FR3, FR5).

Place, tried in order: the Workday address, the page's schema.org data, a "Location: ..." line, and
the line under the title. Page text is only trusted if it names a place the location filter knows.
Posted date: the page's schema.org datePosted (Ashby's board list has none, its job pages do).
"""
import re

from . import jsonld
from .boards.workday import locations_of, places as workday_places
from .details import page_text
from .. import http
from ...core.filtering.rules.location import place_of

_LABEL = re.compile(r"^\W*(?:job |office |primary )?locations?(?:\(s\))?\s*(:.*)?$", re.I)


def _known(text):
    return place_of(text).country is not None


def from_text(text, title):
    """The place named on a job page, as a list of at most one."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        label = _LABEL.match(line)
        if label:
            value = (label.group(1) or "").strip(" :") or (lines[i + 1] if i + 1 < len(lines) else "")
            value = value.split(". ")[0].strip()
            if len(value) <= 120 and _known(value):
                return [value]
    for line, below in zip(lines, lines[1:]):
        if line.strip().lower() == title.strip().lower() and len(below) <= 80 and _known(below):
            return [below.strip()]
    return []


def find_place(source, job):
    return about_job(source, job)["locations"]


def about_job(source, job):
    """{"locations": [...], "posted": "YYYY-MM-DD" or ""} from the job's own page."""
    if source == "workday":           # the job's own API answer, else the place its address names
        try:
            found = workday_places(job.url)
        except Exception:
            found = []
        path = job.url.partition("/en-US/")[2].partition("/")[2]
        return {"locations": found or locations_of("", "/" + path), "posted": ""}
    html = http.get_text(job.url)
    postings = jsonld.job_postings(html)
    places = (jsonld.locations(postings[0]) if postings else []) or from_text(page_text(html), job.title)
    return {"locations": places, "posted": jsonld.date_posted(postings[0]) if postings else ""}
