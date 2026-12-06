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
from ..us_search import is_us, us_only
from ... import http
from ....domain import Job


def us_facet(facets, parameter=""):
    """{parameter: [id]} that limits a search to the US, or None. Every company names its country
    facet differently, and some nest it inside a location group."""
    for f in facets or []:
        name = f.get("facetParameter") or parameter
        if f.get("facetParameter") is None and f.get("id") and "ountry" in parameter and is_us(f.get("descriptor")):
            return {parameter: [f["id"]]}
        found = us_facet(f.get("values"), name)
        if found:
            return found
    return None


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

    def ask(offset, applied):
        return http.get(f"{base}/wday/cxs/{tenant}/{site}/jobs", method="POST",
                        json={"appliedFacets": applied or {}, "limit": 20, "offset": offset,
                              "searchText": query}).json()
    first = {}      # the search that looked for the US choice is also page 1 of a search without one

    def find_us(q):
        first["page"] = ask(0, None)
        return us_facet(first["page"].get("facets"))

    def page(offset, applied):
        return first["page"] if not applied and not offset and "page" in first else ask(offset, applied)
    return us_only(("workday", slug), query, find_us, lambda applied: _search(page, applied, base, site, company))


def _search(ask, applied, base, site, company):
    jobs, offset, total = [], 0, 0
    for _ in range(limits.MAX_PAGES):
        d = ask(offset, applied)
        rows = d.get("jobPostings") or []
        total = total or d.get("total") or 0        # many sites give the total on the first page only
        for j in rows:
            path = j.get("externalPath", "")
            jid = (j.get("bulletFields") or [path.rsplit("_", 1)[-1]])[0]
            locations = locations_of(j.get("locationsText", ""), path)
            if applied and len(locations) and re.fullmatch(r"\d+ Locations?", (j.get("locationsText") or "").strip()):
                locations.append("United States")      # one of several places, not shown in the list
            jobs.append(Job(company, jid, j.get("title", ""), f"{base}/en-US/{site}{path}", locations, j.get("postedOn", ""), "", jid))
        offset += len(rows)
        if not rows or offset >= total:
            break
        time.sleep(limits.PAUSE)
    return jobs


_INFO = {}              # job url -> its jobPostingInfo: the description and the places come from one answer
_KEEP = 200


def job_info(url):
    """The job's own API answer. job.url is https://{tenant}.{wdN}.myworkdayjobs.com/en-US/{site}{path}"""
    if url not in _INFO:
        base, _, rest = url.partition("/en-US/")
        site, _, path = rest.partition("/")
        tenant = base.split("//", 1)[1].split(".", 1)[0]
        if len(_INFO) >= _KEEP:
            _INFO.clear()
        _INFO[url] = http.get(f"{base}/wday/cxs/{tenant}/{site}/{path}").json().get("jobPostingInfo") or {}
    return _INFO[url]


@details("workday")
def fetch_details(config, job):
    """Workday's list has no description; the job's own API address does."""
    return description_text(job_info(job.url).get("jobDescription", ""))


def places(url):
    """Every place the job names, each with its country when the place doesn't say it (Workday
    often gives an office name: "Austin Domain 11 - HomeAway")."""
    info = job_info(url)
    country = ((info.get("jobRequisitionLocation") or {}).get("country") or info.get("country") or {}).get("descriptor", "")
    out = []
    for place in [info.get("location")] + list(info.get("additionalLocations") or []):
        if place and place not in out:
            out.append(place)
    if country and out and country.lower() not in out[0].lower():
        out[0] = f"{out[0]}, {country}"
    return out
