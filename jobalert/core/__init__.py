"""
Core: the job-matching logic, as pure functions over domain types. No network, files or clocks.

    filtering.apply(jobs, FilterConfig)                     -> list[FilteredJob]
    scoring.rank(filtered_jobs, ScoringConfig, industries_of) -> list[ScoredJob]
    lifecycle.reconcile(stored, jobs, at, checked_before)                     -> new / reopened / closed
    health.apply_outcome(health, outcome, now)                -> updated CompanyHealth
    sync.merge_json(path, mine, theirs)                       -> one data file from two copies
"""
from . import filtering, health, lifecycle, scoring, sync

__all__ = ["filtering", "scoring", "lifecycle", "health", "sync"]
