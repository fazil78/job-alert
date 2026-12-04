"""alerts/<id>.json: one file per run that found new matches (FR8).

A GitHub workflow turns each new alert file into one issue that @mentions the owner, which
GitHub emails. One file -> at most one email, however many times it's pushed or re-checked.
"""
from datetime import timedelta

from ...domain.timeutil import now_iso, parse_iso

FOLDER = "alerts"
KEEP_DAYS = 30


class AlertsRepo:
    def __init__(self, files):
        self._files = files

    def save(self, alert):
        self._files.write(f"{FOLDER}/{alert['id']}.json", alert)

    def all(self):
        return [self._files.read(p.relative_to(self._files.root), {}) for p in self._files.glob(f"{FOLDER}/*.json")]

    def prune(self, now=None):
        """Delete alert files older than KEEP_DAYS (their emails went out long ago)."""
        cutoff = parse_iso(now or now_iso()) - timedelta(days=KEEP_DAYS)
        removed = 0
        for p in self._files.glob(f"{FOLDER}/*.json"):
            if parse_iso(self._files.read(p.relative_to(self._files.root), {}).get("at", now_iso())) < cutoff:
                p.unlink()
                removed += 1
        return removed
