"""Amazon (amazon.jobs).

Source: https://www.amazon.jobs/en/search.json (public JSON)
"""
import time
from datetime import datetime

from .. import limits
from ..registry import reader
from ... import http
from ....domain import Job


def _amazon_date(s):
    try:
        return datetime.strptime(s, "%B %d, %Y").date().isoformat()
    except ValueError:
        return ""


def search(query, country="USA"):
    jobs, offset = [], 0
    for _ in range(limits.MAX_PAGES):
        r = http.get("https://www.amazon.jobs/en/search.json", params={
            "base_query": query, "country": country, "result_limit": 100, "offset": offset, "sort": "recent"})
        d = r.json()
        for j in d.get("jobs", []):
            jobs.append(Job("Amazon", str(j.get("id_icims") or j.get("id")), j.get("title", ""),
                            "https://www.amazon.jobs" + j.get("job_path", ""),
                            [j.get("normalized_location") or j.get("location", "")],
                            _amazon_date(j.get("posted_date", "")),
                            (j.get("description") or "") + "\n" + (j.get("basic_qualifications") or ""),
                            str(j.get("id_icims", ""))))
        offset += 100
        if offset >= d.get("hits", 0):
            break
        time.sleep(limits.PAUSE)
    return jobs


@reader("employer:amazon")
def read(config, query, company=""):
    return search(query)
