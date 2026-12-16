"""Work that outlives the web page: the first check, re-scoring, re-checking companies.

Each kind writes its progress to <install>/progress/<kind>.json, which the page reads. The web
server stops when nobody uses it, so this work runs in its own process."""
import json
import os
import subprocess
import sys
import time
from datetime import timedelta

from ..adapters.storage.files import write_atomic
from ..adapters.system.lock import single_run
from ..domain.timeutil import now_iso, parse_iso
from . import companies
from .bootstrap import build
from .quiet_check import quiet_check
from .refilter import refilter, tidy
from .rescore import rescore

WAITING = timedelta(minutes=3)       # asked for a check, and the schedule never started it
STALE = timedelta(minutes=20)        # no news for this long: it stopped
WAIT_SECONDS = 45 * 60


def _file(install, kind):
    return install.base / "progress" / f"{kind}.json"


def _again(install, kind):
    return install.base / "progress" / f"{kind}.again"


def report(install, kind, done, total, running=True, pid=None, **more):
    """pid: the process doing the work (this one unless told otherwise; 0: it's only being started)."""
    write_atomic(_file(install, kind), json.dumps({"done": done, "total": total, "running": running, "at": now_iso(),
                                                   "pid": os.getpid() if pid is None else pid, **more}))


def _gone(pid):
    """True if the process doing the work has ended (the computer restarted, it was stopped...)."""
    try:
        if os.waitpid(pid, os.WNOHANG)[0] == pid:      # one this server started: ended, not yet collected
            return True
    except (ChildProcessError, OSError):
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except OSError:                                    # someone else's process: it exists
        pass
    return False


def progress(install, kind, now=None):
    """{"running", "done", "total", ...} or {} when it never ran."""
    f = _file(install, kind)
    try:
        p = json.loads(f.read_text())
    except (OSError, ValueError):
        return {}
    if p.get("running"):
        starting = p.get("waiting") or p.get("pid") == 0
        late = parse_iso(now or now_iso()) - parse_iso(p["at"]) > (WAITING if starting else STALE)
        if late or p.get("pid") and _gone(p["pid"]):
            p.update(running=False, stopped=True)
    return p


def ask_for_check(install):
    """The Check now button. The schedule's own process does the check, so it goes on without the page."""
    report(install, "check", 0, 0, pid=0, waiting=True)
    write_atomic(install.base / "check-now", now_iso())


def asked_for_check(install, now=None):
    """True once for each press of the button; an old, unanswered one is dropped."""
    f = install.base / "check-now"
    try:
        at = f.read_text().strip()
    except OSError:
        return False
    f.unlink(missing_ok=True)
    return parse_iso(now or now_iso()) - parse_iso(at) < timedelta(minutes=10)


def start(install, kind, *args):
    """Start `kind` ("rescore" | "quiet") in its own process. False if it's already running."""
    if progress(install, kind).get("running"):
        _again(install, kind).touch()             # e.g. settings changed again: it starts over when done
        return False
    report(install, kind, 0, 0, pid=0, **({"names": list(args)} if kind == "quiet" and args else {}))   # a one-company Re-check only toasts
    install.logs.mkdir(parents=True, exist_ok=True)
    with open(install.logs / f"{kind}.log", "a") as log:
        subprocess.Popen([sys.executable, "-m", "jobalert", "background", "--base", str(install.base), kind, *args],
                         cwd=install.base, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         start_new_session=True)
    return True


def _rescore(install, services, names):
    tidy(services.store, companies.industries_of(services.store, services.catalog))
    hidden, returned = refilter(services.store)
    n = rescore(services.store, companies.industries_of(services.store, services.catalog),
                progress=lambda d, t: report(install, "rescore", d, t) if d % 25 == 0 else None)
    return {"rescored": n, "hidden": hidden, "returned": returned}


def _quiet(install, services, names):
    r = quiet_check(services.store, services.catalog, services.finder, services.source, only=names or None,
                    progress=lambda d, t, name: report(install, "quiet", d, t, names=names))
    out = {"names": names, "checked": len(r.checked), "moved": r.moved, "needs_reader": r.needs_reader,
           "skipped": r.skipped}
    if names:          # the per-company Re-check: then everything a check does, for just these
        from .scheduled import recheck_run
        run = recheck_run(services, names)
        if run.ran and run.report.skipped:
            out["board"] = run.report.summary()["skipped_why"][0].get("board", "")
        if run.ran:
            out.update(status=run.report.status, new=len(run.report.new_matches), low_score=len(run.report.low_score),
                       failed=dict(run.report.failed), emailed=bool(run.alert), refused=list(run.report.skipped),
                       failed_why={n: {"why": why, "board": board} for n, (why, board) in run.report.failed_why.items()})
    return out


KINDS = {"rescore": _rescore, "quiet": _quiet}


def run(install, kind, names=(), wait=WAIT_SECONDS):
    """Do the work, waiting for a running check first. Returns what happened."""
    give_up = time.monotonic() + wait
    while True:
        with single_run(install.base / "check.lock") as mine:
            if mine:
                try:
                    report(install, kind, 0, 0, **({"names": list(names)} if names else {}))
                    result = KINDS[kind](install, build(install.data), list(names))
                    while kind == "rescore" and _again(install, kind).exists():
                        _again(install, kind).unlink()
                        result = KINDS[kind](install, build(install.data), [])
                except Exception as e:
                    report(install, kind, 0, 0, running=False, error=f"{type(e).__name__}: {e}"[:200])
                    raise
                report(install, kind, 1, 1, running=False, **result)
                install.pending.touch()          # the schedule syncs it
                return result
        if time.monotonic() > give_up:
            report(install, kind, 0, 0, running=False, error="a check was still running")
            return {}
        report(install, kind, 0, 0, waiting=True, **({"names": list(names)} if names else {}))
        time.sleep(min(5, wait or 1))
