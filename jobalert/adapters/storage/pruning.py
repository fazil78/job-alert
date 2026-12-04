"""Deleting old saved descriptions (FR14)."""
from datetime import timedelta

from ...domain.timeutil import now_iso, parse_iso
from ...domain.keys import job_key

# Jobs with these statuses keep their description for good.
KEEP_DESCRIPTION = {"Saved", "Applied", "Interviewing", "Offer", "Rejected", "Withdrawn"}


def prune_descriptions(store, now=None):
    """Delete descriptions of New and Dismissed jobs first seen over N days ago
    (Settings.app.description_keep_days). Returns how many were deleted."""
    cutoff = parse_iso(now or now_iso()) - timedelta(days=store.settings.get().app.description_keep_days)
    statuses = store.statuses.all()
    removed = 0
    for company, jid, rec in store.jobs.all():
        status = statuses.get(job_key(company, jid), {}).get("status", "New")
        if status in KEEP_DESCRIPTION or parse_iso(rec["first_seen"]) > cutoff:
            continue
        removed += store.descriptions.delete(company, jid)
    return removed
