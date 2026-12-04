"""
Job lifecycle (FR3, FR14): what's new, closed, reopened, possibly reposted or duplicated.

Interface (pure functions):
    reconcile(stored, jobs, at, checked_before) -> Reconciliation     new / reopened / closed ids and updated records
    repost_hint(job, earlier_records, statuses_of) -> str
    merge_by_requisition(scored_jobs) -> list[ScoredJob]
"""
from .reconcile import Reconciliation, reconcile
from .reposts import repost_hint
from .requisitions import merge_by_requisition

__all__ = ["reconcile", "Reconciliation", "repost_hint", "merge_by_requisition"]
