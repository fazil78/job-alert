"""Time helpers. All stored times are UTC ISO strings like "2026-11-23T14:05:00Z"."""
from datetime import datetime, timezone

ISO_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def now_iso():
    return datetime.now(timezone.utc).strftime(ISO_FORMAT)


def parse_iso(ts):
    return datetime.strptime(ts, ISO_FORMAT).replace(tzinfo=timezone.utc)


def date_from_timestamp(ts):
    """Unix seconds -> "YYYY-MM-DD", or "" if it isn't a number."""
    try:
        return datetime.fromtimestamp(int(ts), timezone.utc).date().isoformat()
    except (TypeError, ValueError):
        return ""
