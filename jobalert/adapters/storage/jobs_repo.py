"""jobs/<company>.json: every job seen for one company, as {job_id: record} (FR3, FR14).

Persistence only: what counts as new, closed or reopened is decided by core.lifecycle.

Each record notes the app version that last worked out its details ("by", domain.versions).
Saving never lets this version overwrite what a newer version worked out, whatever the
caller did; the plain facts (seen, closed, title) are still saved.
"""
from ... import __version__
from ...domain.keys import company_key
from ...domain.versions import WORKED_OUT, newer

THIS = __version__


def by_newer(rec):
    """Whether a stored record's details were worked out by a newer app version than this one."""
    return newer(rec.get("by"), THIS)


def _stamped(old, rec):
    """The record to save in place of `old`: a newer version's worked-out details are kept;
    otherwise the record is marked as worked out by this version when those details changed."""
    rec = dict(rec)
    if old is not None and by_newer(old):
        for k in WORKED_OUT + ("by",):
            if k in old:
                rec[k] = old[k]
            else:
                rec.pop(k, None)
    elif old is None or rec.get("by") != old.get("by") or any(rec.get(k) != old.get(k) for k in WORKED_OUT):
        rec["by"] = THIS
    return rec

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

    def save(self, company, records, read=None, combine=None):
        """Replace one company's stored jobs (see _stamped for what a newer version keeps).
        read: the records `records` was worked out from. Jobs a sync changed or brought in since then
        are kept: combine(mine, synced) gives the record for a job in both."""
        with self._files.lock():
            stored = self.of_company(company)
            if read is not None:
                records = dict(records)
                for jid, rec in stored.items():
                    if rec != read.get(jid):
                        records[jid] = combine(records[jid], rec) if jid in records else rec
            self._files.write(self._rel(company), {"company": company, "jobs": {
                jid: _stamped(stored.get(jid), rec) for jid, rec in records.items()}})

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
