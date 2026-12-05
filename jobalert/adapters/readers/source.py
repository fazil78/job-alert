"""ReaderJobSource: the JobSource port (jobalert/ports.py), implemented with the registered readers."""
import dataclasses

from .details import fetch_description
from .registry import read_titles
from .job_place import about_job
from .text import plain


class ReaderJobSource:
    def fetch(self, company, titles, seen_urls=frozenset()):
        """Open jobs at `company` (a CompanySource) matching any of `titles`. How the site is
        searched (per title, once, or all titles together) is the reader's business."""
        jobs = read_titles(company.source, company.detail, list(titles), company.name, seen=seen_urls)
        return [dataclasses.replace(j, description=plain(j.description)) for j in jobs]

    def description(self, company, job):
        """Full description text for one job (fetched only for new jobs)."""
        return plain(fetch_description(company.source, company.detail, job))

    def about(self, company, job):
        """Where the job is and when it was posted, from its own page (only for jobs whose list
        doesn't say): {"locations": [...], "posted": "YYYY-MM-DD" or ""}."""
        return about_job(company.source, job)
