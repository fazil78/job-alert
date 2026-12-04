"""GitHubAPI: the two facts the app checks about the user's GitHub setup (FR10).

    token_expiry()            when the token expires (GitHub sends it with every API answer;
                              None for tokens without an expiry date)
    actions_minutes_used(t)   minutes this repo's workflows used this month. The single-repo token
                              can't read the account-wide total (Phase 0: 403), so the app sums
                              this repo's jobs; Job Alert's repo is normally the only user. Each job
                              counts from its start to its end, rounded up to the minute (as GitHub
                              bills). The runs' "billable" timing field read 0 in testing (Nov 27), so
                              it isn't used.
"""
import math
from datetime import datetime, timezone

import requests

from ..domain.errors import TokenRejected

API = "https://api.github.com"


class GitHubAPI:
    def __init__(self, repo, token):
        self.repo, self._token = repo, token

    def _get(self, path, **params):
        r = requests.get(f"{API}{path}", params=params, timeout=30,
                         headers={"Authorization": f"Bearer {self._token}", "Accept": "application/vnd.github+json"})
        if r.status_code in (401, 403) and "rate limit" not in r.text.lower():
            raise TokenRejected(f"GitHub refused the token ({r.status_code})")
        r.raise_for_status()
        return r

    def repository(self):
        """{"private": bool, "can_write": bool}; None when the token can't see the repository."""
        try:
            r = self._get(f"/repos/{self.repo}").json()
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 404:
                return None
            raise
        return {"private": bool(r.get("private")), "can_write": bool((r.get("permissions") or {}).get("push"))}

    def token_expiry(self):
        header = self._get(f"/repos/{self.repo}").headers.get("github-authentication-token-expiration", "")
        if not header:
            return None
        return datetime.strptime(header.replace(" UTC", ""), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)

    def actions_minutes_used(self, now):
        month_start = now.strftime("%Y-%m-01")
        total_minutes, page = 0, 1
        while True:
            runs = self._get(f"/repos/{self.repo}/actions/runs", created=f">={month_start}", per_page=100,
                             page=page).json().get("workflow_runs", [])
            for run in runs:
                jobs = self._get(f"/repos/{self.repo}/actions/runs/{run['id']}/jobs", per_page=100).json().get("jobs", [])
                for job in jobs:
                    if job.get("started_at") and job.get("completed_at"):
                        seconds = (_time(job["completed_at"]) - _time(job["started_at"])).total_seconds()
                        total_minutes += math.ceil(max(seconds, 1) / 60)
            if len(runs) < 100:
                break
            page += 1
        return total_minutes


def _time(ts):
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
