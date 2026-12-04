"""Simple careers pages that list jobs as plain links.

Config: {"url": careers page (or a list of pages), "link": regex matching job links}
        (found by maintainer/page_config.py)

The page is fetched without a browser, so this only works where the job links are in
the page's HTML. Each link's text is the job title.
"""
import re
from html import unescape
from urllib.parse import urljoin

from ..registry import reader
from ... import http
from ....domain import Job

_ANCHOR = re.compile(r'<a\b[^>]*href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', re.S | re.I)


def page_links(url):
    """(absolute link, link text) for every link on a page."""
    r = http.get(url)
    out = []
    for href, inner in _ANCHOR.findall(r.text):
        text = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", inner))).strip()
        out.append((urljoin(r.url, unescape(href)), text))
    return out


@reader("page", searches=False)
def read(cfg, query, company=""):
    rx = re.compile(cfg["link"])
    urls = cfg["url"] if isinstance(cfg["url"], list) else [cfg["url"]]
    seen, jobs = set(), []
    for href, text in (link for u in urls for link in page_links(u)):
        if not rx.search(href) or not text or href in seen:
            continue
        seen.add(href)
        ids = re.findall(r"\d{3,}", href)
        jobs.append(Job(company, ids[-1] if ids else href, text[:200], href, [], "", "", ids[-1] if ids else ""))
    return jobs
