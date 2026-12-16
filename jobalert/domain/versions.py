"""App versions in saved data, so computers on different versions never undo each other's work.

Every stored job notes the app version that last worked out its details ("by"). An older
version never overwrites what a newer one worked out; a newer one works out again, once,
what an older one stored. Records saved before 0.2.7 have no "by" and count as oldest.
"""
from datetime import date

# What an app version works out about a job (its rules may differ between versions), as opposed
# to plain facts every version reads the same way (first_seen, last_seen, closed, title, ...).
WORKED_OUT = ("matched", "hidden_reason", "judged", "locations", "posted", "requisition_id",
              "fit_label", "fit_reason", "score", "low_score", "score_why", "tags", "rank_lower",
              "filter_reasons", "repost_hint", "shown_because_new_company", "matched_at", "matched_why",
              "page_looked", "place_looked")

# Plain facts about whether and when the job was seen: taken together from whichever copy saw
# the job last (one copy's "closed" must not survive the other's reopening).
SEEN = ("first_seen", "last_seen", "closed", "reopened", "missing_since", "title", "url")


def parse(version):
    """"0.2.7" -> (0, 2, 7); anything else (missing, odd) -> () which counts as oldest."""
    try:
        return tuple(int(x) for x in str(version or "").removeprefix("v").split("."))
    except ValueError:
        return ()


def newer(a, b):
    """Whether version a is newer than version b."""
    return parse(a) > parse(b)


def updates_seen(history, recorded=()):
    """When this computer got each new version: the recorded updates, and for older ones (not recorded
    before 0.2.22) the first check made with a version newer than all before it, marked "by".
    history: runs.json's list, oldest first."""
    out, known, last = list(recorded), {u["to"] for u in recorded}, ""
    for run in history:
        v = run.get("version", "")
        if run.get("where") != "laptop" or not v:
            continue
        if last and newer(v, last) and v not in known:
            out.append({"at": run["at"], "from": last, "to": v, "by": True})
        if newer(v, last):
            last = v
    return sorted(out, key=lambda u: u["at"])


BEHIND_DAYS = 3


def behind(history, mine, now_day, days=BEHIND_DAYS):
    """The newest version another computer (or the cloud) has run checks with, when this one has
    been behind it for more than `days`; else "". history: runs.json's list (each run notes its
    "version" from 0.2.7 on); now_day: today's date as "YYYY-MM-DD"."""
    first = {}
    for run in history:
        v = run.get("version", "")
        if newer(v, mine):
            first[v] = min(first.get(v, run.get("at", "")), run.get("at", ""))
    if not first:
        return ""
    newest = max(first, key=parse)
    since = min(first.values())[:10]
    return newest if since and (date.fromisoformat(now_day) - date.fromisoformat(since)).days > days else ""
