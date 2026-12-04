"""Stable keys for companies and jobs, safe to use in file names."""
import re


def company_key(name):
    """'Acme, Inc.' -> 'acme-inc'."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:80] or "unknown"


def job_key(company, job_id):
    """The key statuses and notes are stored under: 'acme-inc:12345'."""
    return f"{company_key(company)}:{job_id}"
