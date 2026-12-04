"""The weekly quiet-company check (FR12): which companies are due.

A company is quiet when no new job has been seen for QUIET_DAYS; it's re-checked at most
once every RECHECK_DAYS, because a company can move to a new board and leave the old one up.
"""
from datetime import timedelta

from ...domain.timeutil import parse_iso

QUIET_DAYS = 14
RECHECK_DAYS = 7


def quiet_due(healths, now):
    """healths: {company: CompanyHealth} -> sorted names of companies due for the quiet check."""
    t = parse_iso(now)

    def older(ts, days):
        return not ts or parse_iso(ts) < t - timedelta(days=days)

    return sorted(c for c, h in healths.items()
                  if h.last_ok and older(h.last_new or h.last_ok, QUIET_DAYS) and older(h.last_quiet_check, RECHECK_DAYS))
