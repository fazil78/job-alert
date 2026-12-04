"""jobs/<company>.json: every job seen for one company, as {job_id: record} (FR3, FR14).

Persistence only: what counts as new, closed or reopened is decided by core.lifecycle.
"""
from ...domain.keys import company_key

FOLDER = "jobs"


class JobsRepo:
    def __init__(self, files):
        self._files = files
        (files.root / FOLDER).mkdir(parents=True, exist_ok=True)

    def _rel(self, company):
        return f"{FOLDER}/{company_key(company)}.json"

    def of_company(self, company):
        """{job_id: record} for one company ({} if none stored)."""
        return self._files.read(self._rel(company), {"jobs": {}})["jobs"]

    def save(self, company, records):
        """Replace one company's stored jobs."""
        self._files.write(self._rel(company), {"company": company, "jobs": records})

    def update(self, company, changes):
        """Merge fields into stored jobs: changes = {job_id: {field: value}}; unknown ids are ignored."""
        with self._files.lock():
            records = self.of_company(company)
            for jid, fields in changes.items():
                if jid in records:
                    records[jid].update(fields)
            self.save(company, records)

    def companies(self):
        """Names of every company that has stored jobs."""
        for p in self._files.glob(f"{FOLDER}/*.json"):
            yield self._files.read(p.relative_to(self._files.root), {})["company"]

    def all(self):
        """Every stored job, as (company, job_id, record)."""
        for company in self.companies():
            for jid, rec in self.of_company(company).items():
                yield company, jid, rec
