"""Paylocity job boards.

Config: {"guid": "<company guid>"}
Source: job data embedded in https://recruiting.paylocity.com/recruiting/jobs/All/{guid}
"""
import json
import re

from ..registry import reader
from ..text import any_word_in
from ... import http
from ....domain import Job


@reader("paylocity", searches=False)
def read(cfg, query, company=""):
    r = http.get(f"https://recruiting.paylocity.com/recruiting/jobs/All/{cfg['guid']}")
    m = re.search(r"window\.pageData\s*=\s*(\{.*?\});\s*</script>", r.text, re.S)
    if not m:
        raise ValueError("Paylocity page layout changed: job data not found")
    d = json.loads(m.group(1))
    out = []
    for j in d.get("Jobs") or []:
        if any_word_in(j.get("JobTitle", ""), query):
            jid = str(j.get("JobId"))
            loc = (j.get("JobLocation") or {})
            out.append(Job(company, jid, j.get("JobTitle", ""), f"https://recruiting.paylocity.com/Recruiting/Jobs/Details/{jid}",
                           [", ".join(x for x in (loc.get("City"), loc.get("State")) if x)],
                           (j.get("PublishedDate") or "")[:10], "", jid))
    return out
