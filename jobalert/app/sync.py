"""Use case: sync this computer's data folder with the user's repo (FR9).

Every change is saved on the computer first; sync() then commits it and pushes. When the
repo has changes from elsewhere (another computer, the cloud run), both copies are combined
file by file with core.sync's rules (the later change wins) instead of git's own merge, so
there are never conflict markers and history stays a straight line.
"""
import fcntl
import json
import random
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from ..adapters.storage import DATA_PATHS
from ..adapters.storage.files import data_lock, to_json, write_atomic
from ..core.sync import merge_json, merge_text
from ..domain.timeutil import now_iso, parse_iso
from .alerts import drop_emailed, emailed

MAX_ATTEMPTS = 5
PAUSE = (1, 5)          # seconds to wait, at random, after the repo refused a push (another computer pushed)
LOG = "jobalert-sync.json"   # in .git: this computer's own sync record, never synced itself
WARN_FAILS, WARN_HOURS, KEEP_FAILS = 3, 24, 20
_wait = time.sleep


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
    _drop_emailed(contents, ours, theirs)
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


def _is_alert(path):
    return path.startswith("alerts/") and path.endswith(".json")


def _drop_emailed(contents, ours, theirs):
    """Our alerts that haven't reached the repo lose jobs that the repo's new alerts already told
    about; an alert left with none isn't sent at all. Without this, a computer that couldn't push
    its alert before another runner checked would email the same jobs a second time."""
    told = emailed(json.loads(contents[p]) for p in theirs if _is_alert(p) and contents.get(p))
    if not told:
        return
    for p in ours - theirs:
        if _is_alert(p) and contents.get(p):
            alert = json.loads(contents[p])
            kept = drop_emailed(alert, told)
            if kept is not alert:
                contents[p] = None if kept is None else to_json(kept).encode("utf-8")


@contextmanager
def one_at_a_time(remote):
    """One sync at a time on this computer: the page may sync while a check is running (and syncing)."""
    git = Path(remote.folder) / ".git"
    if not git.is_dir():
        yield
        return
    with open(git / "jobalert-sync.lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def sync(remote, message=None, paths=DATA_PATHS):
    """Commit local changes to the data files, take in the repo's, push. Safe to call any time.
    Every result is noted in this computer's sync record (see sync_record)."""
    with one_at_a_time(remote):
        return _note(remote, _sync(remote, message, paths))


def _sync(remote, message, paths):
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
        _wait(random.uniform(*PAUSE))     # rejected: someone pushed in between; fetch and combine again
    return SyncResult("failed", merged, detail="the repo kept changing; try again")


def _log_file(folder):
    return Path(folder) / ".git" / LOG


def sync_record(folder):
    """{"ok_at": last sync after which GitHub had all of this computer's changes, "fails": syncs
    that failed since, "failing_since", "recent": the last failures [{at, status, detail}]}."""
    try:
        return json.loads(_log_file(folder).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _note(remote, result):
    f = _log_file(remote.folder)
    if not f.parent.is_dir():
        return result
    rec, now = sync_record(remote.folder), now_iso()
    if result.status == "ok":
        rec = {"ok_at": now, "fails": 0, "recent": rec.get("recent", [])}
    else:
        rec = {**rec, "fails": rec.get("fails", 0) + 1, "failing_since": rec.get("failing_since") or now,
               "recent": (rec.get("recent", []) + [{"at": now, "status": result.status,
                                                    "detail": result.detail}])[-KEEP_FAILS:]}
    try:
        write_atomic(f, json.dumps(rec, indent=1))
    except OSError:
        pass
    return result


def sync_problem(folder, now=None):
    """What to tell the person when this computer's changes haven't reached GitHub for a while, or ""."""
    rec = sync_record(folder)
    fails, since = rec.get("fails", 0), rec.get("failing_since", "")
    if not fails:
        return ""
    last = (rec.get("recent") or [{}])[-1]
    long = since and parse_iso(now or now_iso()) - parse_iso(since) >= timedelta(hours=WARN_HOURS)
    if fails >= WARN_FAILS and last.get("status") == "failed":
        return (f"Your changes on this computer haven't reached GitHub: the last {fails} syncs failed. "
                "They're kept here and Job Alert keeps trying.")
    if long:
        return ("Your changes on this computer haven't reached GitHub for over a day"
                + (" because GitHub couldn't be reached" if last.get("status") == "offline" else "")
                + ". They're kept here and Job Alert keeps trying.")
    return ""
