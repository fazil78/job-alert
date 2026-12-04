"""Lever job boards.

Config: the board slug.
Source: https://api.lever.co/v0/postings/{slug}?mode=json (includes descriptions).

Measured Nov 26: Lever's public board page has ~95 KB of fixed overhead on the wire, so it's
only smaller than the API for boards with hundreds of jobs. Most Lever companies in the list
are small, and the biggest (Veeva) has no public page, so the API is cheaper overall.
"""
from ..registry import reader
from ..text import all_words_in
from ... import http
from ....domain import Job
from ....domain.timeutil import date_from_timestamp


@reader("lever", searches=False)
def read(slug, query, company=""):
    d = http.get(f"https://api.lever.co/v0/postings/{slug}", params={"mode": "json"}).json()
    out = []
    for j in d if isinstance(d, list) else []:
        if not all_words_in(j.get("text", ""), query):
            continue
        cat = j.get("categories") or {}
        posted = date_from_timestamp(j["createdAt"] // 1000) if j.get("createdAt") else ""
        out.append(Job(company, j["id"], j.get("text", ""), j.get("hostedUrl", ""),
                       cat.get("allLocations") or [cat.get("location", "")], posted,
                       (j.get("descriptionPlain") or "") + "\n" + (j.get("additionalPlain") or ""), ""))
    return out
