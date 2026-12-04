"""statuses.json: each job's status, with its history (FR14).

Every change carries a timestamp, so two copies can be merged with "later change wins" (sync.py)."""
from ...domain.timeutil import now_iso

FILE = "statuses.json"
STATUSES = ("New", "Saved", "Applied", "Interviewing", "Offer", "Rejected", "Withdrawn", "Dismissed")
DEFAULT_STATUS = "New"


class StatusesRepo:
    def __init__(self, files):
        self._files = files

    def all(self):
        return self._files.read(FILE, {})

    def get(self, key):
        return self.all().get(key, {}).get("status", DEFAULT_STATUS)

    def set(self, key, status, at=None):
        """Any status can change to any other; each change is kept in the history."""
        if status not in STATUSES:
            raise ValueError(f"unknown status {status!r}")
        at = at or now_iso()
        with self._files.lock():
            records = self.all()
            rec = records.get(key, {"history": []})
            rec["history"] = rec.get("history", []) + [{"status": status, "at": at}]
            rec.update(status=status, at=at)
            records[key] = rec
            self._files.write(FILE, records)

    def replace_all(self, records):
        self._files.write(FILE, records)
