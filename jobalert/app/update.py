"""Use case: "Update available" and the one-click update (FR10).

The check runs once a day with the schedule and its result is kept in install.json. The button
starts `python -m jobalert update` as its own process, because the update restarts the web server.
The update waits for a running check to finish, then runs the new version's own install.py."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import timedelta
from pathlib import Path

from .. import __version__
from ..adapters.git_remote import GitRemote
from ..adapters.storage import Store
from ..adapters.system.lock import single_run
from ..adapters.updates import Updates, parse_version
from ..domain.timeutil import now_iso, parse_iso
from .scheduled import github_remote
from .sync import sync

CHECK_EVERY_HOURS = 24
WAIT_FOR_CHECK_SECONDS = 45 * 60
STALE_MINUTES = 75          # an update still "running" after this long died


def check_for_update(install, updates=None, now=None):
    """Once a day: remember the newest version. Never raises (being offline is normal)."""
    now = now or now_iso()
    last = install.info().get("update_checked", "")
    if last and parse_iso(now) - parse_iso(last) < timedelta(hours=CHECK_EVERY_HOURS):
        return
    try:
        release = (updates or Updates()).newer_than(__version__)
    except Exception:
        return
    install.save(update_checked=now, update_version=release.version if release else "")


def available(install):
    """The newer version's number, or ""."""
    version = install.info().get("update_version", "")
    new, mine = parse_version(version), parse_version(__version__)
    return version if new and mine and new > mine else ""


def state(install, now=None):
    """{"state": "" | "running" | "failed", "message": ...}: what the page shows."""
    s = install.info().get("update", {})
    if s.get("state") == "running" and parse_iso(now or now_iso()) - parse_iso(s["at"]) > timedelta(minutes=STALE_MINUTES):
        return {"state": "failed", "message": "The update stopped before it finished."}
    return s


def _set(install, name, message=""):
    install.save(update={"state": name, "message": message, "at": now_iso()})


def start(install):
    """The button: run the update as a separate process. False if one is already running."""
    if not available(install) or state(install).get("state") == "running":
        return False
    _set(install, "running", "Getting the new version")
    install.logs.mkdir(parents=True, exist_ok=True)
    with open(install.logs / "update.log", "a") as log:
        subprocess.Popen([sys.executable, "-m", "jobalert", "update", "--base", str(install.base)], cwd=install.base,
                         stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
    return True


class Button:
    """What the web page needs: is there an update, how is it going, start it."""

    def __init__(self, install):
        self._install = install

    def available(self):
        return available(self._install)

    def state(self):
        return state(self._install)

    def start(self):
        return start(self._install)


def run_update(install, updates=None, installer=None, wait=WAIT_FOR_CHECK_SECONDS):
    """Download the newest version and run its installer. Returns the message shown to the person."""
    installer = installer or _install
    try:
        _set(install, "running", "Getting the new version")
        updates = updates or Updates()
        release = updates.newer_than(__version__)
        if not release:
            install.save(update_version="")
            _set(install, "", "")
            return "Job Alert is already up to date."
        with tempfile.TemporaryDirectory() as tmp:
            source = updates.download(release, tmp)
            give_up = time.monotonic() + wait
            while True:
                with single_run(install.base / "check.lock") as mine:
                    if mine:
                        _set(install, "running", f"Installing version {release.version}")
                        installer(source, install.base)
                        break
                if time.monotonic() > give_up:
                    raise RuntimeError("a check was still running")
                _set(install, "running", "Waiting for a check to finish")
                time.sleep(min(5, wait or 1))
        install.save(update_version="")
        _set(install, "", "")
        return f"Updated to version {release.version}."
    except Exception as e:
        message = f"The update didn't work, so you still have version {__version__}. {str(e)[:200]}"
        _set(install, "failed", message)
        return message


def _install(source, base):
    # the standard Python that made this app's venv, not the venv's own: it is being replaced
    python = getattr(sys, "_base_executable", "") or sys.executable
    r = subprocess.run([python, str(Path(source) / "install.py"), "--base", str(base), "--update"],
                       capture_output=True, text=True, timeout=1200, cwd=base)
    print(r.stdout + r.stderr, flush=True)
    if r.returncode:
        raise RuntimeError((r.stderr.strip().splitlines() or ["the installer stopped"])[-1])


def replace_workflows(install, template, token=None, remote=None):
    """After an update: put the new version's workflow files into the person's repo, if they changed.
    Returns "", "ok", or why it couldn't (the old workflows keep working)."""
    store = Store(install.data)
    if store.settings.get().app.storage != "github":
        return ""
    if remote is None:
        class services:
            pass
        services.store = store
        remote = github_remote(services, token)
    if not isinstance(remote, GitRemote) or not remote.is_repo():
        return ""
    source, target = Path(template) / ".github", install.data / ".github"
    files = [p.relative_to(source) for p in source.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    changed = [f for f in files if not (target / f).exists() or (target / f).read_bytes() != (source / f).read_bytes()]
    if not changed:
        return "ok"
    first = sync(remote)                        # only this change is left to push
    if first.status != "ok":
        return f"the cloud check's files will be updated later: {first.detail}"
    before = {f: (target / f).read_bytes() if (target / f).exists() else None for f in changed}
    for f in changed:
        (target / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(source / f, target / f)
    remote.commit_all("Job Alert update: workflow files", paths=[".github"])
    pushed = remote.push()
    if pushed.status == "ok":
        return "ok"
    remote.undo_last_commit()                   # e.g. the token may not change workflows: never block data sync
    for f, old in before.items():
        if old is not None and (target / f).read_bytes() != old:
            (target / f).write_bytes(old)
    return f"the cloud check's files couldn't be updated: {pushed.detail}"
