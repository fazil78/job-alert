"""Keka career pages.

Config: {"slug": "acme", "org": "<org guid>"}
Source: https://{slug}.keka.com/careers/api/embedjobs/default/active/{org}
"""
from ..registry import reader
from ..text import any_word_in
from ... import http
from ....domain import Job


@reader("keka", searches=False)
def read(cfg, query, company=""):
    d = http.get(f"https://{cfg['slug']}.keka.com/careers/api/embedjobs/default/active/{cfg['org']}").json()
    return [Job(company, str(j["id"]), j.get("title", ""), f"https://{cfg['slug']}.keka.com/careers/jobdetails/{j['id']}",
                [], "", j.get("description") or "", "")
            for j in d if any_word_in(j.get("title", ""), query)]
