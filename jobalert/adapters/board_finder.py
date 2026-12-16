"""BoardFinder: find which job board a company's careers page links to now (FR12 weekly check).

Reads the careers page without a browser, follows one "jobs / openings" link if the page
itself names no board, recognises board links with readers/detection.py, and keeps the first
candidate whose reader actually returns jobs. Pages that only build their links in a browser
can't be checked this way; those come back as None (the company then needs a reader).
"""
import json
import re

from ..domain import CompanySource
from ..domain.errors import RateLimited
from . import http
from .readers import read
from .readers.detection import candidates
from .readers.generic.page import page_links

_JOBS_LINK = re.compile(r"\b(open (positions|roles|jobs)|job openings|current openings|search jobs|view (all )?jobs|"
                        r"see (all )?jobs|all jobs|openings)\b", re.I)


class BoardFinder:
    def find(self, company):
        """A CompanySource for the board the careers page links to, or None."""
        if not company.careers_url:
            return None
        try:
            links = page_links(company.careers_url)   # RateLimited passes up: the caller retries next week
        except http.RequestError:
            return None
        found = self._first_working(company, links)
        if found:
            return found
        follow = next((href for href, text in links if _JOBS_LINK.search(text) and href.startswith("http")), None)
        if follow:
            try:
                return self._first_working(company, page_links(follow))
            except http.RequestError:
                return None
        return None

    def _first_working(self, company, links):
        tried = set()
        for href, _ in links:
            for source, config in candidates(href):
                detail = json.dumps(config) if isinstance(config, dict) else config
                if (source, detail) in tried:
                    continue
                tried.add((source, detail))
                try:
                    if read(source, detail, "", company.name):
                        return CompanySource(company.name, source, detail, company.industries, company.careers_url)
                except RateLimited:        # not an answer either way: the caller tries again later
                    raise
                except Exception:
                    continue
        return None
