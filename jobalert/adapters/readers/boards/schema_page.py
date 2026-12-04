"""Careers pages that embed their open jobs as schema.org JobPosting data.

Config: the careers page URL.
"""
from .. import jsonld
from ..registry import reader
from ..text import all_words_in
from ... import http
from ....domain import Job


@reader("schema.org", searches=False)
def read(url, query, company=""):
    out = []
    for p in jsonld.job_postings(http.get_text(url)):
        title = jsonld.title(p)
        if not all_words_in(title, query):
            continue
        jid = jsonld.posting_id(p) or p.get("url") or title
        out.append(Job(company, jid, title, p.get("url") or url, jsonld.locations(p), jsonld.date_posted(p),
                       jsonld.description(p), jsonld.posting_id(p)))
    return out
