"""Use case: turn a run's report into an alert for the email (FR8, Q3.3, Q3.4, Q7.2)."""
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..domain.posted import local_day, posted_day
from .check_run import RunReport

TOP = 15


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
        "top": [{"title": s.job.title, "company": s.job.company, "fit": s.label, "why": s.reason,
                 "score": s.score, "url": s.job.url,
                 "location": ", ".join(list(s.job.locations[:2]) + s.extra_locations[:1]),
                 "posted": posted(s), "found": _short(found),
                 "new_company": s.job.company in report.first_fetch}
                for s in new[:TOP]],
        "broken": report.broken,
        "skipped_in_cloud": report.skipped if report.where == "cloud" else [],
    }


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
    if alert:
        store.alerts.save(alert)
    store.alerts.prune(now=report.started)
    return alert
