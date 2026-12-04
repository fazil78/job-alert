"""Use case: restore the data to an earlier date (FR9). GitHub storage only.

The data is put back as it was at the last change on or before the chosen time, and saved
as a new change on top of the history, so a restore can itself be undone by restoring again.
"""
from dataclasses import dataclass

from ..adapters.storage import DATA_PATHS
from ..domain.timeutil import now_iso
from .sync import sync


@dataclass
class RestoreResult:
    status: str        # "ok" | "no_history" (nothing saved that early) | "offline" | "failed"
    restored_to: str = ""
    detail: str = ""


def restore(remote, when):
    first = sync(remote)                       # be up to date before going back
    if first.status != "ok":
        return RestoreResult(first.status, detail=first.detail)
    commit = remote.commit_before(when)
    if not commit:
        return RestoreResult("no_history", detail=f"nothing was saved on or before {when}")
    remote.checkout_files(commit)
    remote.commit_all(f"Restore to {when} (made {now_iso()})", paths=list(DATA_PATHS))
    pushed = sync(remote)
    return RestoreResult(pushed.status, restored_to=commit, detail=pushed.detail)
