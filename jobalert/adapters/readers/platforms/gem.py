"""Gem job boards.

Config: {"slug": "acme"}
Source: https://api.gem.com/job_board/v0/{slug}/job_posts/
"""
from ..registry import reader
from ..text import any_word_in
from ... import http
from ....domain import Job


@reader("gem", searches=False)
def read(cfg, query, company=""):
    d = http.get(f"https://api.gem.com/job_board/v0/{cfg['slug']}/job_posts/").json()
    return [Job(company, str(j.get("id", "")), j.get("title", ""), j.get("absolute_url", ""),
                [(j.get("location") or {}).get("name", "")] if isinstance(j.get("location"), dict) else [],
                (j.get("first_published_at") or j.get("updated_at") or "")[:10], j.get("content") or "", "")
            for j in d if any_word_in(j.get("title", ""), query)]
