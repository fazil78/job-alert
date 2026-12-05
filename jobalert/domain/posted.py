"""Posted dates (FR3): the date a company gives for a job, read from whatever its site says.

Sites give an ISO date ("2026-11-03"), or Workday's words ("Posted Today", "Posted 3 Days Ago",
"Posted 30+ Days Ago"), or nothing. Words are counted from the day Job Alert found the job.
"""
import re
from datetime import date, timedelta, timezone

from .timeutil import parse_iso

MONTH_PLUS = 31          # "30+ Days Ago" is older than any 30-day window


def local_day(iso_time, zone=timezone.utc):
    """The calendar day of a stored UTC time, in the person's time zone."""
    return parse_iso(iso_time).astimezone(zone).date() if iso_time else None


def posted_day(posted, found):
    """(day, over_a_month) for a job found on `found` (a date). day is None if the site gave no date."""
    text = (posted or "").strip()
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)", text)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3])), False
        except ValueError:
            return None, False
    if not found:
        return None, False
    low = text.lower()
    if re.search(r"\btoday\b|\bjust posted\b", low):
        return found, False
    if "yesterday" in low:
        return found - timedelta(days=1), False
    m = re.search(r"(\d+)\s*(\+)?\s*days?\s+ago", low)
    if m:
        if m[2]:
            return found - timedelta(days=MONTH_PLUS), True
        return found - timedelta(days=int(m[1])), False
    return None, False


def age_day(posted, first_seen, zone=timezone.utc):
    """The day a job counts from in time windows: its posted day, else the day it was found."""
    found = local_day(first_seen, zone)
    day, _ = posted_day(posted, found)
    return day or found


def within(posted, first_seen, days, today, zone=timezone.utc):
    """True if the job was posted in the last `days` days (0: any time). Dates have no time,
    so 1 day means today or yesterday."""
    if not days:
        return True
    day = age_day(posted, first_seen, zone)
    return day is None or day >= today - timedelta(days=days)
