"""SAP SuccessFactors career sites (RMK).

Config: {"base": "https://careers.acme.com"}
Source: {base}/search/?q=...&startrow=N (HTML, job links /job/{slug}/{id}/)
"""
import re
import time
from html import unescape

from .. import limits
from ..registry import reader
from ... import http
from ....domain import Job


@reader("rmk")
def read(cfg, query, company=""):
    """SAP SuccessFactors career sites (RMK): {"base": "https://careers.acme.com"}.
    {base}/search/?q=...&startrow=N lists jobs as links /job/{slug}/{id}/."""
    base = cfg["base"].rstrip("/")
    jobs, seen, start = [], set(), 0
    for _ in range(limits.MAX_PAGES):
        r = http.get(f"{base}/search/", params={"q": query, "startrow": start})
        rows = re.findall(r'href="(/job/[^"]+?/(\d+)/?)"[^>]*>\s*(?:<[^>]+>\s*)*([^<]{2,200})', r.text)
        added = 0
        for path, jid, title in rows:
            if jid not in seen:
                seen.add(jid)
                added += 1
                jobs.append(Job(company, jid, unescape(title).strip(), base + path, [], "", "", jid))
        if not added:
            break
        start += added
        time.sleep(limits.PAUSE)
    return jobs
