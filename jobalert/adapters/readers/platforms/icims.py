"""iCIMS classic job portals.

Config: {"slug": "careers-acme"}
Source: https://{slug}.icims.com/jobs/search (HTML)
"""
import re
import time

from .. import limits
from ..details import details, page_text
from ..registry import reader
from ..text import strip_html
from ... import http
from ....domain import Job


@reader("icims")
def read(cfg, query, company=""):
    slug = cfg["slug"]
    jobs, seen, page = [], set(), 0
    for _ in range(limits.MAX_PAGES):
        r = http.get(f"https://{slug}.icims.com/jobs/search",
                 params={"ss": 1, "searchKeyword": query, "in_iframe": 1, "pr": page})
        found = []
        for url, jid, inner in re.findall(r'href="(https://[^"]+\.icims\.com/jobs/(\d+)/[^"]+/job)[^"]*"[^>]*>(.*?)</a>', r.text, re.S):
            # the title is the link's heading; some sites put a hidden "Title" label before it
            head = re.search(r"<h[1-6][^>]*>(.*?)</h[1-6]>", inner, re.S)
            title = strip_html(head.group(1) if head else re.sub(r'<span[^>]*field-label[^>]*>.*?</span>', "", inner, flags=re.S))
            if title:
                found.append((url, jid, title))
        new = [(u, i, t) for u, i, t in found if i not in seen]
        for url, jid, title in new:
            seen.add(jid)
            jobs.append(Job(company, jid, title, url, [], "", "", jid))
        if not new:
            break
        page += 1
        time.sleep(limits.PAUSE)
    return jobs


@details("icims")
def fetch_details(cfg, job):
    """The job page is a frame shell; the in_iframe view holds the text."""
    sep = "&" if "?" in job.url else "?"
    return page_text(http.get_text(f"{job.url}{sep}in_iframe=1"))
