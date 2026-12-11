"""Use case: one scheduled run — on the computer every 2 hours, or the once-a-day cloud check.

    GitHub storage:  claim the run (hand-over) -> check -> write the alert -> sync (push)
    local storage:   check -> write the alert
The email itself is sent by the repo's workflow from the alert file (FR8).
"""
import socket
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from ..adapters import http
from ..adapters.git_remote import GitRemote
from ..domain.timeutil import now_iso, parse_iso
from . import check_run as check_run_module
from .alerts import record_alert
from .check_run import run_check
from .handover import claim_run
from .sync import sync

LAPTOP_WINDOW_HOURS = 12     # the cloud skips when the computer ran this recently
SOON_HOURS = 0.25            # the Check now button: 5 minutes after another computer's run (the claim allows 10 minutes' slack)
CLOUD_CLAIM_HOURS = 2        # another runner's claim younger than this means a check is under way


@dataclass
class ScheduledResult:
    ran: bool
    reason: str = ""
    report: object = None
    alert: dict = None
    sync_status: str = ""


def github_remote(services, token):
    repo = services.store.settings.get().app.github_repo
    return GitRemote(services.store.root, url=f"https://github.com/{repo}.git", token=token)


def cloud_due(settings, last_cloud, now):
    """(due, reason). GitHub starts scheduled workflows late or not at all, so the workflow is
    given many chances each night: the first one from cloud_from_hour (the person's local time)
    does that day's check, the rest stop here."""
    zone = ZoneInfo(settings.app.timezone)
    local = parse_iso(now).astimezone(zone)
    if last_cloud and parse_iso(last_cloud).astimezone(zone).date() == local.date():
        return False, "the cloud already checked today"
    if local.hour < settings.app.cloud_from_hour:
        return False, f"too early: the daily check starts from {settings.app.cloud_from_hour}:00"
    return True, ""


def scheduled_run(services, where="laptop", remote=None, progress=None, limit=None, force=False, now=None, soon=False):
    """where: "laptop" or "cloud". remote: a GitRemote when storage is GitHub, else None.
    limit: check only the first N companies (testing). force: ignore the cloud's once-a-day rule.
    soon: asked for by the person, so it needn't be a full interval after the last one."""
    store = services.store
    if store.too_new:                       # a newer version changed the data: wait for the update, write nothing
        return ScheduledResult(False, f"update needed: {store.too_new}")
    settings = store.settings.get()
    if where == "cloud":
        due, why = cloud_due(settings, store.runs.get().get("last_cloud", ""), now or now_iso())
        if not due and not force:
            return ScheduledResult(False, why)
        http.RETRIES = 1                    # Workday may block the cloud: retry once, then skip
        check_run_module.WORKERS = 4        # pace requests from GitHub's servers
    if remote is not None:
        me = "cloud" if where == "cloud" else f"laptop:{socket.gethostname()}"
        interval = CLOUD_CLAIM_HOURS if where == "cloud" else SOON_HOURS if soon else settings.app.fetch_every_hours
        claim = claim_run(remote, store, me, interval,
                          laptop_window_hours=LAPTOP_WINDOW_HOURS if where == "cloud" else None)
        if not claim.run:
            return ScheduledResult(False, claim.reason)
    elif settings.app.paused:
        return ScheduledResult(False, "paused")
    report = run_check(store, services.source, services.catalog, services.connectivity, where=where,
                       progress=progress, finder=services.finder, limit=limit)
    alert = record_alert(store, report)
    status = sync(remote, f"Run {report.started} ({where}): {len(report.new_matches)} new").status if remote else ""
    return ScheduledResult(True, report.status, report, alert, status)


def recheck_run(services, names, now=None):
    """The Re-check button, after its job-board lookup: a check of just these companies, with its
    alert written like any check's (the schedule pushes it, and GitHub emails it)."""
    store = services.store
    if store.too_new:
        return ScheduledResult(False, f"update needed: {store.too_new}")
    report = run_check(store, services.source, services.catalog, services.connectivity, where="laptop",
                       now=now, only=names)
    return ScheduledResult(True, report.status, report, record_alert(store, report))
