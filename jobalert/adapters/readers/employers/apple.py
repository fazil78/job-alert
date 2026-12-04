"""Apple jobs.

Source: job data embedded in jobs.apple.com/en-us/search
"""
import json
import re
import time

from .. import limits
from ..registry import reader
from ..text import all_words_in
from ... import http
from ....domain import Job


def search(query, location="united-states-USA"):
    jobs = []
    for page in range(1, limits.MAX_PAGES + 1):
        r = http.get("https://jobs.apple.com/en-us/search",
                 params={"search": query, "sort": "relevance", "location": location, "page": page})
        m = re.search(r'__staticRouterHydrationData = JSON.parse\((".*?")\);', r.text, re.S)
        if not m:
            raise ValueError("Apple jobs page layout changed: job data not found")
        s = json.loads(json.loads(m.group(1)))["loaderData"]["search"]
        rows = s.get("searchResults") or []
        for j in rows:
            jobs.append(Job("Apple", j["id"], j.get("postingTitle", ""),
                            f"https://jobs.apple.com/en-us/details/{j['positionId']}/{j.get('transformedPostingTitle', '')}",
                            [", ".join(x for x in (loc.get("name"), loc.get("countryName")) if x)
                             for loc in j.get("locations", [])],
                            (j.get("postDateInGMT") or "")[:10], j.get("jobSummary", ""), j.get("reqId", "")))
        if (not rows or page * len(rows) >= (s.get("totalRecords") or 0)
                or not any(all_words_in(j.get("postingTitle", ""), query) for j in rows)):
            break
        time.sleep(limits.PAUSE)
    return jobs


@reader("employer:apple")
def read(config, query, company=""):
    return search(query)
