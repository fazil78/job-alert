#!/usr/bin/env python3
"""
Turn new alert files (alerts/<id>.json) into GitHub issues that @mention the repo owner.
GitHub emails the owner about the mention (Phase 0: a plain bot issue notifies no one).

One issue per alert file: before creating one, the script looks for an existing issue
carrying the alert's id, so re-runs and repeated pushes never send a second email.
Standard library only, so the workflow needs no installs.

GitHub sometimes fails for a moment (an internal error, Dec 10). Each request is tried again a
few times; if GitHub still fails, the run ends with a warning, not as failed, so GitHub sends no
"run failed" email for a problem on its side. The alert keeps no issue, and the next run sends
it, saying it's late: every run also sends recent alerts that never got their email.

Usage (in a workflow):
    python .github/scripts/notify.py <before-sha> <after-sha>     alerts added between two commits, then any unsent
    python .github/scripts/notify.py --all                          every unsent alert in the repo
Env: GITHUB_TOKEN, GITHUB_REPOSITORY, GITHUB_REPOSITORY_OWNER
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API = "https://api.github.com"
LABEL = "job-alert"
ZERO = "0" * 40
WAITS = (10, 30, 60)            # seconds before each retry: about 2 minutes in all
CATCH_UP_DAYS = 3               # unsent alerts this recent are sent by any run
LATE = timedelta(hours=1)
_sleep = time.sleep


class GitHubDown(Exception):
    """GitHub kept failing on its side (5xx, too many requests, no connection)."""


def _github_side(e):
    if isinstance(e, urllib.error.HTTPError):
        return e.code >= 500 or e.code == 429
    return isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError))


def api(method, path, body=None):
    for wait in WAITS + (None,):
        req = urllib.request.Request(f"{API}{path}", method=method, data=json.dumps(body).encode() if body else None,
                                     headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                                              "Accept": "application/vnd.github+json", "User-Agent": "job-alert"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read() or b"null")
        except Exception as e:
            if not _github_side(e):
                raise
            if wait is None:
                raise GitHubDown(f"{method} {path}: {e}") from e
            print(f"GitHub failed ({e}); trying again in {wait} s", flush=True)
            _sleep(wait)


def added_alerts(before, after):
    if before in ("", ZERO):
        cmd = ["git", "ls-tree", "-r", "--name-only", after, "alerts/"]
    else:
        cmd = ["git", "diff", "--name-only", "--diff-filter=A", before, after, "--", "alerts/"]
    return [p for p in subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.split() if p.endswith(".json")]


def sent_ids(repo):
    """Alert ids that already have an issue, from this repo's job-alert issues (newest 500).
    Listing, not GitHub search: search can lag a minute behind and let a duplicate through."""
    out = set()
    for page in range(1, 6):
        issues = api("GET", f"/repos/{repo}/issues?labels={LABEL}&state=all&per_page=100&page={page}")
        for i in issues:
            body = i.get("body") or ""
            if "job-alert-id: " in body:
                out.add(body.split("job-alert-id: ", 1)[1].split()[0])
        if len(issues) < 100:
            break
    return out


def _parse(at):
    return datetime.fromisoformat(at.replace("Z", "+00:00"))


def recent_alerts(now, days=CATCH_UP_DAYS):
    out = []
    for p in sorted(Path("alerts").glob("*.json")):
        try:
            if now - _parse(json.loads(p.read_text())["at"]) <= timedelta(days=days):
                out.append(str(p))
        except (ValueError, KeyError):
            continue
    return out


def late_note(alert, now):
    """For an alert that an earlier run should have sent (not this run's own) and is well past
    its check: GitHub couldn't send it then."""
    if alert.get("test") or now - _parse(alert["at"]) < LATE:
        return ""
    return (f"This email is late: these jobs were found at {alert['at'][:16].replace('T', ' ')} UTC, "
            "but GitHub had a problem sending the email then.")


def test_body(alert, owner):
    return (f"@{owner} This is a test from Job Alert. If it reached your email, alerts are working.\n\n"
            f"<!-- job-alert-id: {alert['id']} -->")


def issue_body(alert, owner, late=""):
    lines = ([late, ""] if late else []) + [f"@{owner} Job Alert found **{alert['new_count']} new matching job"
             f"{'s' if alert['new_count'] != 1 else ''}**"
             + (" (from the cloud check while your computer was off)" if alert["where"] == "cloud" else "") + ".", ""]
    if alert["top"]:
        dated = any("found" in j for j in alert["top"])        # alerts from versions before 0.2.6 have no dates
        lines += ["| Fit | Job | Company | Location |" + (" Posted | Found |" if dated else "") + " Why |",
                  "| --- | --- | --- | --- |" + (" --- | --- |" if dated else "") + " --- |"]
        lines += [f"| {j.get('fit') or j['score']} | [{j['title']}]({j['url']}) | {j['company']} | {j['location']} | "
                  + (f"{j.get('posted', '')} | {j.get('found', '')} | " if dated else "")
                  + f"{j.get('why', '')} |" for j in alert["top"]]
        if alert["new_count"] > len(alert["top"]):
            lines += ["", f"…and {alert['new_count'] - len(alert['top'])} more. Open Job Alert on your computer for the full list."]
    if alert.get("older_count"):
        lines += ["", f"{alert['older_count']} more were posted over {alert['email_days']} days ago, so they aren't listed here; "
                  "they're in the app. Change how far back emails go in the app's Settings."]
    if alert["low_score_count"]:
        lines += ["", f"{alert['low_score_count']} more scored low; they're in the app's **Low score** list."]
    if any(j.get("new_company") for j in alert["top"]):
        lines += ["", "Some of these are shown because the company was just added: all its current matches count as new."]
    if alert["broken"]:
        lines += ["", "**Companies that couldn't be checked for 3 days:** " + ", ".join(alert["broken"])
                  + ". A fix will arrive in an app update."]
    if alert.get("skipped_in_cloud"):
        lines += ["", f"The cloud check couldn't reach {len(alert['skipped_in_cloud'])} companies; your computer "
                  "will check them on its next run."]
    lines += ["", "Each job's score and how it was worked out are in its details in the app.",
              "", f"<!-- job-alert-id: {alert['id']} -->"]
    return "\n".join(lines)


def send(repo, owner, paths, now, pushed=()):
    sent = sent_ids(repo)
    for path in paths:
        alert = json.loads(Path(path).read_text())
        if alert["id"] in sent:
            print(f"{alert['id']}: already sent")
            continue
        n = alert["new_count"]
        title = f"{n} new job match{'es' if n != 1 else ''} — {alert['at'][:10]}" if n else \
            f"{alert['low_score_count']} new low-score jobs — {alert['at'][:10]}"
        body = issue_body(alert, owner, "" if path in pushed else late_note(alert, now))
        if alert.get("test"):
            title, body = "Job Alert: test notification", test_body(alert, owner)
        api("POST", f"/repos/{repo}/issues", {"title": title, "body": body, "labels": [LABEL]})
        sent.add(alert["id"])
        print(f"{alert['id']}: issue created")


def main(args, now=None):
    repo, owner = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_REPOSITORY_OWNER"]
    now = now or datetime.now(timezone.utc)
    pushed = [] if args == ["--all"] else added_alerts(*args)
    paths = pushed + [p for p in recent_alerts(now) if p not in pushed]
    try:
        send(repo, owner, paths, now, pushed)
    except GitHubDown as e:
        # a problem on GitHub's side: not a failed run (that would email "run failed");
        # the next run sends what's left, saying it's late
        print(f"::warning::GitHub had a problem, so some emails wait for the next run: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
