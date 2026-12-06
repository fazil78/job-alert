"""
schema.org JobPosting data embedded in pages as JSON-LD.

Shared by the careers-page reader (boards/schema_page.py) and the sitemap reader
(generic/sitemap.py), so both read the data the same way.
"""
import json
import re
from html import unescape

from .text import description_text

_SCRIPT = re.compile(r'<script[^>]+application/ld(?:\+|&#x2B;|&#43;)json[^>]*>(.*?)</script>', re.S | re.I)   # some sites escape the +


def job_postings(html):
    """Every JobPosting object in a page's JSON-LD blocks."""
    out = []
    for block in _SCRIPT.findall(html or ""):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        if isinstance(data, list):
            items = data
        elif isinstance(data, dict):
            items = data.get("@graph") or data.get("itemListElement") or [data]
        else:
            items = []
        for it in items:
            if isinstance(it, dict) and isinstance(it.get("item"), dict):   # ItemList entries wrap the posting
                it = it["item"]
            if isinstance(it, dict) and "JobPosting" in str(it.get("@type")):
                out.append(it)
    return out


def locations(posting):
    """Readable place names from a JobPosting's jobLocation."""
    locs = posting.get("jobLocation") or []
    names = []
    for loc in locs if isinstance(locs, list) else [locs]:
        addr = (loc or {}).get("address") if isinstance(loc, dict) else None
        if isinstance(addr, dict):
            country = addr.get("addressCountry") if isinstance(addr.get("addressCountry"), str) else ""
            name = ", ".join(v for v in (addr.get("addressLocality"), addr.get("addressRegion"), country) if v)
            if name:
                names.append(name)
    return names


def posting_id(posting):
    ident = posting.get("identifier")
    return str(ident.get("value", "")) if isinstance(ident, dict) else str(ident or "")


def title(posting):
    return unescape(posting.get("title") or "").strip()


def description(posting):
    return description_text(posting.get("description"))


def date_posted(posting):
    return str(posting.get("datePosted") or "")[:10]
