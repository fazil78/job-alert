"""Jobvite job boards.

Config: {"slug": "acme"}
Source: https://jobs.jobvite.com/{slug}/search (HTML)
"""
import re
from html import unescape

from ..registry import reader
from ... import http
from ....domain import Job


@reader("jobvite")
def read(cfg, query, company=""):
    slug = cfg["slug"]
    r = http.get(f"https://jobs.jobvite.com/{slug}/search", params={"q": query})
    rows = re.findall(r'href="(/' + re.escape(slug) + r'/job/([A-Za-z0-9]+))"[^>]*>\s*(?:<[^>]+>\s*)*([^<]{2,200})', r.text)
    seen, out = set(), []
    for path, jid, title in rows:
        if jid not in seen:
            seen.add(jid)
            out.append(Job(company, jid, unescape(title).strip(), f"https://jobs.jobvite.com{path}", [], "", "", jid))
    return out
