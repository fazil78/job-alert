"""Use cases on the person's computer: the scheduled tick, opening the app, installing and removing it."""
import shutil
import sys
import webbrowser
from datetime import timedelta

from ..adapters.system import manager as default_manager
from ..adapters.system import ports
from ..adapters.system.lock import single_run
from ..domain.timeutil import now_iso, parse_iso
from ..adapters.storage import prune_descriptions
from . import background, setup_steps
from .bootstrap import build
from .scheduled import github_remote, scheduled_run
from .sync import sync
from . import update
from .update import check_for_update

SLACK_MINUTES = 10


def check_due(store, now):
    """A check is due when the last one that worked is an interval old (less a little slack)."""
    last = store.runs.get().get("last_laptop", "")
    hours = store.settings.get().app.fetch_every_hours
    return not last or parse_iso(now) - parse_iso(last) >= timedelta(hours=hours) - timedelta(minutes=SLACK_MINUTES)


def _log_progress(done, total, company, outcome, still_running, seconds):
    if outcome == "waiting" or done % 25 == 0 or done == total:
        waiting = f"; still fetching {', '.join(still_running[:3])}" if outcome == "waiting" else ""
        print(f"[{seconds:5.0f}s] {done}/{total} companies done{waiting}", flush=True)


def tick(install, token=None, now=None, services=None, remote=None, run=scheduled_run,
         update_check=check_for_update):
    """What the schedule runs, whatever woke it (timer, a pending change, the network): a check if
    one is due, otherwise push pending changes. Returns a one-line summary for the log."""
    with single_run(install.base / "check.lock") as mine:
        if not mine:
            return "another check is running"
        services = services or build(install.data)
        if services.store.too_new:
            return _update_needed(install, services.store.too_new, update_check)
        settings = services.store.settings.get()
        if not setup_steps.ready_to_check(install, settings):
            return "not set up yet"
        asked = background.asked_for_check(install)
        if settings.app.storage == "github" and remote is None:
            remote = github_remote(services, token)
        update_check(install)
        if asked or check_due(services.store, now or now_iso()):
            print(now or now_iso(), "starting a check" + (" (Check now button)" if asked else ""), flush=True)
            background.report(install, "check", 0, 0)

            def progress(done, total, company, outcome, still_running, seconds):
                _log_progress(done, total, company, outcome, still_running, seconds)
                if done % 5 == 0 or outcome == "waiting" or done == total:
                    background.report(install, "check", done, total)
            why = ""
            try:
                r = run(services, where="laptop", remote=remote, progress=progress, **({"soon": True} if asked else {}))
                why = "" if r.ran else r.reason
                if r.ran:
                    prune_descriptions(services.store)
            finally:
                background.report(install, "check", 0, 0, running=False, asked=asked, reason=why)
            return f"check: {r.report.summary()}" if r.ran else f"no check: {r.reason}"
        if remote is not None:
            return f"sync: {sync(remote).status}"
        return "nothing to do"


def _update_needed(install, why, update_check, start=None):
    """Another computer's newer version changed the data format: this one doesn't check or sync
    (it could undo the change) and updates itself as soon as the new version can be found."""
    update_check(install, every_hours=1)
    started = (start or update.start)(install)
    return f"no check: update needed ({why}); " + ("updating" if started else "no update found yet")


def open_app(install, manager=None, open_url=webbrowser.open):
    """The launcher: make sure the app answers at its address, move it if another program took the
    port, and open the browser. Returns the message shown, or ""."""
    manager = manager or default_manager(install)
    message = ""
    if not ports.is_job_alert(install.port):
        old = install.port
        try:
            if ports.is_free(old):
                manager.reregister_server()          # nobody is listening: the address lost its registration
            else:
                install.save(port=ports.free_port(old + 1))
                manager.reregister_server()
                message = f"Another program is using Job Alert's address, so it moved from {old} to {install.port}."
        except RuntimeError as e:
            message = f"Job Alert couldn't start. {e}"
            manager.say(message)
            return message
        if not ports.is_job_alert(install.port):
            message = f"Job Alert didn't answer. Its log is in {install.logs}."
            manager.say(message)
            return message
        if message:
            manager.say(message)
    open_url(f"http://127.0.0.1:{install.port}/")
    return message


def note_update(install, version, keep=50):
    """Remember when this computer got a new version (the Activity page lists it)."""
    before = install.info().get("version", "")
    if before and before != version:
        install.save(updates=(install.info().get("updates", []) + [{"at": now_iso(), "from": before, "to": version}])[-keep:])


def register(install, version, manager=None):
    """Last step of setup (the venv is already in place): choose a port, write and load the schedule."""
    install.make_folders()
    if not ports.is_job_alert(install.port, timeout=2):
        install.save(port=ports.free_port(install.port))
    note_update(install, version)
    install.save(version=version)
    manager = manager or default_manager(install)
    manager.write()
    manager.register()


def uninstall(install, token=None, manager=None, delete_token=None, delete_data=False):
    """Remove everything installed. The repo's data stays, with the pause switch on (otherwise the
    cloud check would keep emailing). The local data folder stays unless delete_data."""
    notes = []
    services = build(install.data) if install.data.exists() else None
    settings = services.store.settings.get() if services else None
    if settings and settings.app.storage == "github":
        services.store.settings.save(settings.changed("app", paused=True))
        status = sync(github_remote(services, token), "Uninstalled: paused").status
        notes.append("The cloud check is paused." if status == "ok" else
                     "Couldn't reach GitHub to pause the cloud check: turn off the Cloud check workflow in your repo.")
    (manager or default_manager(install)).remove()
    if delete_token:
        delete_token()
    for name in ("venv", "background", "template", "progress", "logs", "install.json", "pending", "check.lock", "check-now"):
        p = install.base / name
        shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
    if delete_data:
        shutil.rmtree(install.data, ignore_errors=True)
    elif install.data.exists():
        notes.append(f"Your data is still in {install.data}.")
    return notes


def activated_socket():
    if sys.platform == "darwin":
        from ..adapters.system.mac import activated_socket as get
    else:
        from ..adapters.system.linux import activated_socket as get
    return get()
