"""Use case: turn a run's report into an alert for the email (FR8, Q3.3, Q3.4, Q7.2)."""
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..core.place_text import readable_places
from ..domain.posted import local_day, posted_day
from .check_run import RunReport

TOP = 15


def key(job):
    return f"{job.company}/{job.job_id}"


def _short(day):
    return f"{day.day} {day:%b}"


def alert_from_report(report: RunReport, email_days=0, zone=timezone.utc):
    """The alert for a run that found new matches, or None if there's nothing to email (Q8.3).
    email_days: only jobs posted in the last N days are emailed (0: any time); jobs with no
    posted date always are (Q3.3)."""
    found = local_day(report.started, zone)
    since = found - timedelta(days=email_days) if email_days else None

    def recent(s):
        day, _ = posted_day(s.job.posted, found)
        return since is None or day is None or day >= since
    new, low = [s for s in report.new_matches if recent(s)], [s for s in report.low_score if recent(s)]
    older = len(report.new_matches) - len(new)
    if not new and not low:
        return None

    def posted(s):
        day, over = posted_day(s.job.posted, found)
        return "Over a month ago" if over else _short(day) if day else "Not shown"
    stamp = report.started.replace("-", "").replace(":", "")
    return {
        "id": f"{stamp}-{report.where}",
        "at": report.started,
        "where": report.where,
        "new_count": len(new),
        "low_score_count": len(low),
        "older_count": older,
        "email_days": email_days,
        "jobs": [key(s.job) for s in new],          # every job in it, so a later sync can tell what's been emailed
        "low_jobs": [key(s.job) for s in low],
        "top": [{"key": key(s.job), "title": s.job.title, "company": s.job.company, "fit": s.label, "why": s.reason,
                 "score": s.score, "url": s.job.url,
                 "location": "; ".join(readable_places(list(s.job.locations[:2]) + list(s.extra_locations[:1]))),
                 "posted": posted(s), "found": _short(found),
                 "new_company": s.job.company in report.first_fetch}
                for s in new[:TOP]],
        "broken": report.broken,
        "skipped_in_cloud": report.skipped if report.where == "cloud" else [],
    }


def emailed(alerts):
    """Jobs these alerts tell about: their keys, and URLs (alerts before 0.2.10 list only their top jobs)."""
    out = set()
    for a in alerts:
        out.update(a.get("jobs", []), a.get("low_jobs", []))
        out.update(j.get("key", j.get("url")) for j in a.get("top", []))
        out.update(j["url"] for j in a.get("top", []) if j.get("url"))
    return out


def drop_emailed(alert, already):
    """The alert without jobs that another runner's alert already told about, or None if none are left.
    (Two runners can find the same job when one couldn't push its alert before the other checked.)"""
    if alert.get("test"):
        return alert

    def told(j):
        return j.get("key") in already or j.get("url") in already
    top = [j for j in alert.get("top", []) if not told(j)]
    gone_top = len(alert.get("top", [])) - len(top)
    already = already | {j.get("key") for j in alert.get("top", []) if told(j)}
    if "jobs" in alert:
        jobs = [k for k in alert["jobs"] if k not in already]
        low = [k for k in alert.get("low_jobs", []) if k not in already]
        new_count, low_count = len(jobs), len(low)
    else:
        jobs, low = None, None
        new_count, low_count = alert["new_count"] - gone_top, alert["low_score_count"]
    if (new_count, low_count) == (alert["new_count"], alert["low_score_count"]) and not gone_top:
        return alert
    if not new_count and not low_count:
        return None
    out = {**alert, "top": top, "new_count": new_count, "low_score_count": low_count}
    if jobs is not None:
        out["jobs"], out["low_jobs"] = jobs, low
    return out


def test_alert(store, at):
    """An alert whose email only says that alerts are working (setup and Settings)."""
    alert = {"id": f"{at.replace('-', '').replace(':', '')}-test", "at": at, "where": "test", "test": True,
             "new_count": 0, "low_score_count": 0, "top": [], "broken": [], "skipped_in_cloud": []}
    store.alerts.save(alert)
    return alert


def record_alert(store, report):
    """Save the alert (if any) and drop old ones. Returns the alert or None."""
    app = store.settings.get().app
    try:
        zone = ZoneInfo(app.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        zone = timezone.utc
    alert = alert_from_report(report, app.email_posted_days, zone)
    if alert:              # a sync during the check may have brought in another runner's alert about the same jobs
        alert = drop_emailed(alert, emailed(store.alerts.all()))
    if alert:
        store.alerts.save(alert)
    store.alerts.prune(now=report.started)
    return alert
