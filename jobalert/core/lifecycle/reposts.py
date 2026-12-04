"""Repost hints (FR14): a new job id at the same company with exactly the same title as an
earlier job is only *possibly* a repost, so it gets a hint and stays a separate job."""
from ..filtering.wording import normalize


def repost_hint(job, earlier_records, statuses_of):
    """A plain-English hint, or "".

    job               the new Job
    earlier_records   {job_id: record} of the company's other stored jobs
    statuses_of       job_id -> (status, date) the user set on it, or None"""
    title = normalize(job.title)
    for jid, rec in earlier_records.items():
        if jid == job.job_id or normalize(rec.get("title", "")) != title:
            continue
        status = statuses_of(jid)
        if status and status[0] not in ("New",):
            return f"Possibly a repost of a job you marked {status[0]} on {status[1][:10]}"
        return f"Possibly a repost of a job first seen on {rec.get('first_seen', '')[:10]}"
    return ""
