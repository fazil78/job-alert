"""ReaderJobSource: the JobSource port (jobalert/ports.py), implemented with the registered readers."""
from .details import fetch_description
from .registry import read_titles


class ReaderJobSource:
    def fetch(self, company, titles, seen_urls=frozenset()):
        """Open jobs at `company` (a CompanySource) matching any of `titles`. How the site is
        searched (per title, once, or all titles together) is the reader's business."""
        return read_titles(company.source, company.detail, list(titles), company.name, seen=seen_urls)

    def description(self, company, job):
        """Full description text for one job (fetched only for new jobs)."""
        return fetch_description(company.source, company.detail, job)
