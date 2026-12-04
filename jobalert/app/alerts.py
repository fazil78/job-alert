"""Use case: turn a run's report into an alert for the email (FR8, Q3.4, Q7.2)."""
from .check_run import RunReport

TOP = 15


def alert_from_report(report: RunReport):
    """The alert for a run that found new matches, or None if there's nothing to email (Q8.3)."""
    if not report.new_matches and not report.low_score:
        return None
    stamp = report.started.replace("-", "").replace(":", "")
    return {
        "id": f"{stamp}-{report.where}",
        "at": report.started,
        "where": report.where,
        "new_count": len(report.new_matches),
        "low_score_count": len(report.low_score),
        "top": [{"title": s.job.title, "company": s.job.company, "fit": s.label, "why": s.reason,
                 "score": s.score, "url": s.job.url,
                 "location": ", ".join(list(s.job.locations[:2]) + s.extra_locations[:1]),
                 "new_company": s.job.company in report.first_fetch}
                for s in report.new_matches[:TOP]],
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
    alert = alert_from_report(report)
    if alert:
        store.alerts.save(alert)
    store.alerts.prune(now=report.started)
    return alert
