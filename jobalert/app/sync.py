"""Use case: sync this computer's data folder with the user's repo (FR9).

Every change is saved on the computer first; sync() then commits it and pushes. When the
repo has changes from elsewhere (another computer, the cloud run), both copies are combined
file by file with core.sync's rules (the later change wins) instead of git's own merge, so
there are never conflict markers and history stays a straight line.
"""
import json
from dataclasses import dataclass, field

from ..adapters.storage import DATA_PATHS
from ..adapters.storage.files import data_lock
from ..core.sync import merge_json, merge_text
from ..domain.timeutil import now_iso

MAX_ATTEMPTS = 5


@dataclass
class SyncResult:
    status: str                    # "ok" | "offline" (changes kept, pushed later) | "failed"
    merged_from_remote: list = field(default_factory=list)   # files that took others' changes
    pushed: bool = False
    detail: str = ""


def _combine(remote, path, mine_bytes, theirs_bytes):
    if mine_bytes is None:
        return theirs_bytes
    if theirs_bytes is None:
        return mine_bytes
    if path.endswith(".json"):
        merged = merge_json(path, json.loads(mine_bytes), json.loads(theirs_bytes))
        return (json.dumps(merged, indent=1, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    return merge_text(path, mine_bytes, theirs_bytes)


def _bring_in_remote(remote):
    """Make HEAD contain the remote's commits plus ours. Returns the files that changed."""
    base, head = remote.merge_base(), remote.head()
    if head is None:                                   # brand new folder: take the remote as it is
        remote.move_head_to_remote()
        remote.take_remote_files()
        return remote.changed_paths(None, "HEAD")
    theirs_ref = "origin/main"
    if remote.is_ancestor(theirs_ref, "HEAD"):         # nothing new over there
        return []
    if remote.is_ancestor("HEAD", theirs_ref):         # only they changed: just move forward
        changed = remote.changed_paths(head, theirs_ref)
        remote.fast_forward()
        return changed
    ours = set(remote.changed_paths(base, "HEAD"))
    theirs = set(remote.changed_paths(base, theirs_ref))
    # a file changed on one side only takes that side's copy; only files both changed are combined
    contents = {p: remote.read("HEAD", p) if p not in theirs
                else remote.read(theirs_ref, p) if p not in ours
                else _combine(remote, p, remote.read("HEAD", p), remote.read(theirs_ref, p))
                for p in ours | theirs}
    remote.move_head_to_remote()
    for p, data in contents.items():
        target = remote.folder / p
        if data is None:
            if target.exists():
                target.unlink()
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    remote.commit_all(f"Combine changes ({now_iso()})", paths=sorted(contents))
    return sorted(theirs)


def sync(remote, message=None, paths=DATA_PATHS):
    """Commit local changes to the data files, take in the repo's, push. Safe to call any time."""
    message = message or f"Job Alert update ({now_iso()})"
    with data_lock(remote.folder):
        remote.commit_all(message, paths=paths)
    merged = []
    for _ in range(MAX_ATTEMPTS):
        if not remote.fetch():
            return SyncResult("offline", merged, detail="the repo couldn't be reached; changes are kept here")
        if remote.remote_has_branch():
            with data_lock(remote.folder):
                remote.commit_all(message, paths=paths)       # an edit saved while fetching
                merged += _bring_in_remote(remote)
        if remote.head() is None:
            return SyncResult("ok", merged)
        result = remote.push()
        if result.status == "ok":
            return SyncResult("ok", sorted(set(merged)), pushed=True)
        if result.status == "failed":
            return SyncResult("failed", merged, detail=result.detail)
        # rejected: someone pushed in between; fetch and combine again
    return SyncResult("failed", merged, detail="the repo kept changing; try again")
