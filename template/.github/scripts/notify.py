#!/usr/bin/env python3
"""
Turn new alert files (alerts/<id>.json) into GitHub issues that @mention the repo owner.
GitHub emails the owner about the mention (Phase 0: a plain bot issue notifies no one).

One issue per alert file: before creating one, the script looks for an existing issue
carrying the alert's id, so re-runs and repeated pushes never send a second email.
Standard library only, so the workflow needs no installs.

Usage (in a workflow):
    python .github/scripts/notify.py <before-sha> <after-sha>     alerts added between two commits
    python .github/scripts/notify.py --all                          every alert file in the repo
Env: GITHUB_TOKEN, GITHUB_REPOSITORY, GITHUB_REPOSITORY_OWNER
"""
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

API = "https://api.github.com"
LABEL = "job-alert"
ZERO = "0" * 40


def api(method, path, body=None):
    req = urllib.request.Request(f"{API}{path}", method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                                          "Accept": "application/vnd.github+json", "User-Agent": "job-alert"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"null")


def added_alerts(before, after):
    if before in ("", ZERO):
        cmd = ["git", "ls-tree", "-r", "--name-only", after, "alerts/"]
    else:
        cmd = ["git", "diff", "--name-only", "--diff-filter=A", before, after, "--", "alerts/"]
    return [p for p in subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.split() if p.endswith(".json")]


def already_sent(repo, alert_id):
    """Looks through this repo's job-alert issues (newest first) for the alert's id. Listing,
    not GitHub search: search can lag a minute behind and let a duplicate through."""
    marker = f"job-alert-id: {alert_id} "
    for page in range(1, 6):
        issues = api("GET", f"/repos/{repo}/issues?labels={LABEL}&state=all&per_page=100&page={page}")
        if any(marker in (i.get("body") or "") for i in issues):
            return True
        if len(issues) < 100:
            return False
    return False


def test_body(alert, owner):
    return (f"@{owner} This is a test from Job Alert. If it reached your email, alerts are working.\n\n"
            f"<!-- job-alert-id: {alert['id']} -->")


def issue_body(alert, owner):
    lines = [f"@{owner} Job Alert found **{alert['new_count']} new matching job"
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


def main(args):
    repo, owner = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_REPOSITORY_OWNER"]
    paths = sorted(str(p) for p in Path("alerts").glob("*.json")) if args == ["--all"] else added_alerts(*args)
    for path in paths:
        alert = json.loads(Path(path).read_text())
        if already_sent(repo, alert["id"]):
            print(f"{alert['id']}: already sent")
            continue
        n = alert["new_count"]
        title = f"{n} new job match{'es' if n != 1 else ''} — {alert['at'][:10]}" if n else \
            f"{alert['low_score_count']} new low-score jobs — {alert['at'][:10]}"
        body = issue_body(alert, owner)
        if alert.get("test"):
            title, body = "Job Alert: test notification", test_body(alert, owner)
        api("POST", f"/repos/{repo}/issues", {"title": title, "body": body, "labels": [LABEL]})
        print(f"{alert['id']}: issue created")


if __name__ == "__main__":
    main(sys.argv[1:])
