"""Breezy HR job boards.

Config: {"slug": "acme"}
Source: https://{slug}.breezy.hr/json
"""
from ..registry import reader
from ..text import any_word_in
from ... import http
from ....domain import Job


@reader("breezy", searches=False)
def read(cfg, query, company=""):
    slug = cfg["slug"]
    d = http.get(f"https://{slug}.breezy.hr/json").json()
    return [Job(company, j["id"], j.get("name", ""), j.get("url", ""),
                [(j.get("location") or {}).get("name", "")], (j.get("published_date") or "")[:10], "", j["id"])
            for j in d if any_word_in(j.get("name", ""), query)]
