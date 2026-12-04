"""Comparing company names."""
import re

_SUFFIX = re.compile(r"\b(inc|incorporated|llc|ltd|limited|corp|corporation|co|company|lp|llp|plc|usa|us|the)\b")


def match_key(name):
    """'The Acme Company, Inc.' -> 'acme': the same for the same company written differently."""
    return re.sub(r"[^a-z0-9]+", "", _SUFFIX.sub(" ", name.lower()))
