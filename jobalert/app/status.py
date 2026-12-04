"""Use case: the GitHub status checks the app shows (FR10).

    - the token expires in 3 weeks or less: say so and explain how to renew it;
      already expired or revoked: say so clearly
    - 10% or less of the month's free Actions minutes left: warn
"""
from dataclasses import dataclass
from datetime import timedelta

from ..domain.errors import TokenRejected
from ..domain.timeutil import now_iso, parse_iso

WARN_BEFORE = timedelta(weeks=3)
FREE_MINUTES = 2000          # GitHub Free, private repos
WARN_LEFT_SHARE = 0.10


@dataclass
class StatusCheck:
    token_expires: object = None      # datetime or None (no expiry)
    token_problem: str = ""           # "expires_soon" | "expired" | ""
    minutes_used: float = None
    minutes_problem: str = ""         # "low" | ""
    messages: tuple = ()


def check_status(api, now=None, free_minutes=FREE_MINUTES):
    now_dt = parse_iso(now or now_iso())
    out, messages = StatusCheck(), []
    try:
        out.token_expires = api.token_expiry()
    except TokenRejected:
        out.token_problem = "expired"
        out.messages = ("Your GitHub token has expired or was revoked. Create a new one in GitHub settings "
                        "and paste it into Job Alert's Settings.",)
        return out
    if out.token_expires and out.token_expires - now_dt <= WARN_BEFORE:
        days = max(0, (out.token_expires - now_dt).days)
        out.token_problem = "expires_soon"
        messages.append(f"Your GitHub token expires in {days} day{'s' if days != 1 else ''}. Create a new one in GitHub "
                        f"settings before then and paste it into Job Alert's Settings.")
    out.minutes_used = api.actions_minutes_used(now_dt)
    if free_minutes - out.minutes_used <= free_minutes * WARN_LEFT_SHARE:
        out.minutes_problem = "low"
        messages.append(f"Job Alert's cloud checks have used {out.minutes_used:.0f} of this month's "
                        f"{free_minutes} free GitHub Actions minutes.")
    out.messages = tuple(messages)
    return out
