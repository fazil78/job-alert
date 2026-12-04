"""How two copies of each data file are combined (FR9 Q9.3: when two computers change the
same thing, the later change wins). Pure functions over the files' parsed JSON."""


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


def merge_job_records(mine, theirs):
    """jobs/<company>.json records. The copy that saw the job more recently wins, but the job
    keeps the earliest first-seen time either copy has."""
    out = dict(mine)
    for jid, rec in theirs.items():
        if jid not in out:
            out[jid] = rec
            continue
        newer = rec if _job_time(rec) > _job_time(out[jid]) else out[jid]
        first_seen = min(x for x in (rec.get("first_seen", ""), out[jid].get("first_seen", "")) if x) \
            if rec.get("first_seen") or out[jid].get("first_seen") else ""
        out[jid] = {**newer, "first_seen": first_seen}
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
        if company not in states or _health_time(h) > _health_time(states[company]):
            states[company] = h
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
