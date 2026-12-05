"""How two copies of each data file are combined (FR9 Q9.3: when two computers change the
same thing, the later change wins). Pure functions over the files' parsed JSON.

Copies may come from different app versions, so records are combined detail by detail: a
detail only one copy has (say, from a newer version) is always kept."""
from ...domain.versions import SEEN, WORKED_OUT, newer


def later_wins_by_key(mine, theirs, stamp="at"):
    """{key: {stamp: time, ...}}: for each key keep the entry with the later time (statuses, notes)."""
    out = dict(mine)
    for key, value in theirs.items():
        if key not in out or value.get(stamp, "") > out[key].get(stamp, ""):
            out[key] = value
    return out


def later_file(mine, theirs, stamp):
    """Whole-file "later wins" by one timestamp field (settings.json: saved_at)."""
    return theirs if theirs.get(stamp, "") > mine.get(stamp, "") else mine


def _job_time(rec):
    return max(rec.get("last_seen", ""), rec.get("closed", ""), rec.get("reopened", ""))


def _take(out, source, fields):
    for k in fields:
        if k in source:
            out[k] = source[k]
        else:
            out.pop(k, None)


def merge_job_record(a, b):
    """One job's two copies, detail by detail:
    - when it was seen (and closed or reopened): from the copy that saw it last;
    - what was worked out about it (match, score, place, posted date): from the copy written by
      the newer app version (the later copy if the same), with blanks filled from the other;
    - any other detail (from a newer version): kept, the later copy's on a clash;
    - first seen: the earliest either copy has."""
    later, earlier = (b, a) if _job_time(b) > _job_time(a) else (a, b)
    out = {**earlier, **later}
    _take(out, later, SEEN)
    if newer(earlier.get("by"), later.get("by")):
        judge, other = earlier, later
    else:
        judge, other = later, earlier
    _take(out, judge, WORKED_OUT + ("by",))
    for k in ("locations", "posted", "requisition_id", "page_looked", "place_looked"):
        if not out.get(k) and other.get(k):
            out[k] = other[k]
    seen = [x for x in (a.get("first_seen"), b.get("first_seen")) if x]
    if seen:
        out["first_seen"] = min(seen)
    return out


def merge_job_records(mine, theirs):
    """jobs/<company>.json records: each job in both copies is combined by merge_job_record."""
    out = dict(mine)
    for jid, rec in theirs.items():
        out[jid] = merge_job_record(out[jid], rec) if jid in out else rec
    return out


def _health_time(h):
    return max([h.get("last_ok", ""), h.get("last_quiet_check", "")] + [d for d in h.get("failed_days", [])])


def merge_companies(mine, theirs):
    """companies.json: the person's preferences as one block (later prefs_at wins); each
    company's health from whichever copy has the more recent news about it."""
    prefs = later_file(mine, theirs, "prefs_at")
    out = {k: v for k, v in prefs.items() if k != "state"}
    states = dict(mine.get("state", {}))
    for company, h in theirs.get("state", {}).items():
        mine_h = states.get(company)
        if mine_h is None:
            states[company] = h
        elif _health_time(h) > _health_time(mine_h):
            states[company] = {**mine_h, **h}       # details only the other copy has are kept
        else:
            states[company] = {**h, **mine_h}
    out["state"] = states
    return out


def merge_runs(mine, theirs, keep=200):
    """runs.json: both copies' run history, without duplicates, oldest first."""
    seen, history = set(), []
    for run in sorted(mine.get("history", []) + theirs.get("history", []), key=lambda r: r.get("at", "")):
        key = (run.get("at"), run.get("where"))
        if key not in seen:
            seen.add(key)
            history.append(run)
    return {"last_laptop": max(mine.get("last_laptop", ""), theirs.get("last_laptop", "")),
            "last_cloud": max(mine.get("last_cloud", ""), theirs.get("last_cloud", "")),
            "history": history[-keep:]}
