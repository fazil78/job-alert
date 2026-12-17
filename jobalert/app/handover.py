"""Use case: run hand-over (FR9 Q9.4, NQ1.3) — only one runner fetches per interval.

Each runner, at its scheduled time:
1. syncs, then reads the claim in the repo (who ran last, when);
2. skips if someone ran less than one interval ago (plus a few minutes' slack);
3. otherwise writes its own claim and pushes it. GitHub accepts only one of two competing
   pushes: the runner whose push is accepted runs. A rejected claim is withdrawn (never
   merged), the other runner's claim is taken in, and the check is repeated.
The cloud fallback also skips when the laptop ran within its 12-hour interval.
"""
from dataclasses import dataclass
from datetime import timedelta

from ..domain.timeutil import now_iso, parse_iso
from .sync import one_at_a_time, sync

SLACK_MINUTES = 10
MAX_ATTEMPTS = 3


@dataclass
class Claim:
    run: bool
    reason: str


def _recent(at, now, hours):
    return bool(at) and parse_iso(at) > parse_iso(now) - timedelta(hours=hours) + timedelta(minutes=SLACK_MINUTES)


def claim_run(remote, store, me, interval_hours, now=None, laptop_window_hours=None):
    """Decide whether this runner (`me`: "laptop:<name>" or "cloud") runs now.
    laptop_window_hours: for the cloud fallback, skip if the laptop ran within this many hours."""
    now = now or now_iso()
    for _ in range(MAX_ATTEMPTS):
        result = sync(remote)
        if result.status != "ok":
            return Claim(False, f"couldn't reach the repo: {result.detail}")
        if store.settings.get().app.paused:
            return Claim(False, "paused")
        if laptop_window_hours and _recent(store.runs.get().get("last_laptop", ""), now, laptop_window_hours):
            return Claim(False, "the computer ran recently")
        last = store.claim.get()
        # A finished cloud check doesn't stand in for the computer's: the cloud can't read every site
        # (Workday refuses it). One still under way does, so the two never overlap.
        cloud_done = (last["by"] == "cloud" and me != "cloud"
                      and store.runs.get().get("last_cloud", "") >= last["at"])
        if _recent(last["at"], now, interval_hours) and not cloud_done:
            return Claim(False, f"{last['by'] or 'another runner'} ran at {last['at']}")
        with one_at_a_time(remote):
            store.claim.set(now, me)
            remote.commit_all(f"Run claimed by {me} ({now})", paths=["run_claim.json"])
            pushed = remote.push()
            if pushed.status == "ok":
                return Claim(True, "claimed")
            remote.undo_last_commit()                # lost the race: take theirs in and look again
        if pushed.status == "failed":
            return Claim(False, f"couldn't reach the repo: {pushed.detail}")
    return Claim(False, "the repo kept changing; trying next time")
