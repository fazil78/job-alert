"""How one run's results change each company's health (FR12, NFR1)."""
import dataclasses

OK, FAILED, SKIPPED = "ok", "failed", "skipped"   # skipped: the site said "too many requests" (not a failure)


def is_connection_failure(outcomes):
    """True when most companies failed in the same run: the problem is the user's connection,
    so no company's failure count should change (FR12)."""
    attempted = [o for o in outcomes.values() if o in (OK, FAILED)]
    return bool(attempted) and sum(o == FAILED for o in attempted) > len(attempted) / 2


def note_refusal(health, now):
    """This computer was told "too many requests": not a failure, but worth saying when it lasts for days."""
    day = now[:10]
    return health if day in health.skipped_days else dataclasses.replace(health, skipped_days=[*health.skipped_days, day])


def apply_outcome(health, outcome, now, found_new=False):
    """New CompanyHealth after one run. Returns (health, event) where event is
    "returned" when a defunct company works again (it returns automatically, Q12.3),
    "broke" on the run that makes it broken, or ""."""
    day = now[:10]
    h = dataclasses.replace(health, failed_days=list(health.failed_days), skipped_days=list(health.skipped_days))
    event = ""
    if outcome == OK:
        h.failed_days, h.skipped_days, h.last_ok = [], [], now
        if found_new:
            h.last_new = now
        if h.defunct:
            h.defunct, event = False, "returned"
    elif outcome == FAILED:
        was_broken = h.broken
        if day not in h.failed_days:
            h.failed_days.append(day)
        if h.broken and not was_broken:
            event = "broke"
    return h, event
