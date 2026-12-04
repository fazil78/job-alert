"""
Storage adapter (FR9): everything the tool keeps, as plain files in one data folder.
Implements the store ports in jobalert/ports.py.

The same folder is used for local storage and, later, as the user's GitHub repo, so the
layout is chosen for small, readable git diffs and easy merging:

    format.json                  data-format version (data_format.py upgrades old folders)
    settings.json                the person's settings (never secrets)
    jobs/<company>.json          every job seen for one company
    descriptions/<job>.txt       saved description text of matched jobs
    statuses.json, notes.json    per-job status history and notes, timestamped
    companies.json               the person's company changes and per-company run state
    runs.json                    run history

Usage:  store = Store(folder); store.jobs.record_fetch(...); store.statuses.set(key, "Applied")
Every write is atomic (files.py). Times are UTC ISO strings (jobalert/domain/timeutil.py).
"""
from .data_format import FORMAT, FormatTooNew
from ...domain.keys import company_key, job_key
from .pruning import prune_descriptions
from .statuses_repo import STATUSES
from .store import DATA_PATHS, Store
from .sync import merge_statuses_and_notes, merge_timestamped

__all__ = ["Store", "DATA_PATHS", "FORMAT", "FormatTooNew", "STATUSES", "company_key", "job_key",
           "prune_descriptions", "merge_statuses_and_notes", "merge_timestamped"]
