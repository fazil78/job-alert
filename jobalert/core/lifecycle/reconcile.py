"""Compare one fetch of a company with what was stored before (FR3, FR14)."""
from dataclasses import dataclass, field


@dataclass
class Reconciliation:
    records: dict                                    # the updated {job_id: record}, ready to store
    new: list = field(default_factory=list)          # ids never seen before
    reopened: list = field(default_factory=list)     # ids that were closed and came back (certain reposts)
    closed: list = field(default_factory=list)       # ids that disappeared in this fetch
    first_fetch: bool = False                        # this company was never read before (Q3.1)


def reconcile(stored, jobs, at, checked_before=False):
    """stored: {job_id: record} from earlier fetches; jobs: every Job the source returned now;
    checked_before: an earlier fetch of this company worked, even if it returned no jobs.

    A job is new if no earlier fetch saw it. Jobs missing now are marked closed; a closed
    job whose id comes back is reopened, keeping its first-seen time and history.
    Returns a Reconciliation; `stored` is not modified."""
    records = {jid: dict(rec) for jid, rec in stored.items()}
    result = Reconciliation(records, first_fetch=not stored and not checked_before)
    current = set()
    for job in jobs:
        current.add(job.job_id)
        rec = records.get(job.job_id)
        if rec is None:
            result.new.append(job.job_id)
            rec = records[job.job_id] = {"first_seen": at}
        elif rec.pop("closed", None):
            rec["reopened"] = at
            result.reopened.append(job.job_id)
        # a source may report a job it didn't re-read with an empty title: keep what's stored
        rec.pop("missing_since", None)
        rec.update(last_seen=at, title=job.title or rec.get("title", ""), url=job.url or rec.get("url", ""))
    for jid in current & set(stored):           # the company edited the title: a job left out under the
        rec = records[jid]                      # old one is judged again (check_run reads "judged")
        if rec.get("title") != stored[jid].get("title") and not rec.get("matched"):
            rec["judged"] = ""
            rec.pop("hidden_reason", None)
    for jid, rec in records.items():
        if jid in current or rec.get("closed"):
            continue
        if not rec.get("missing_since"):        # searches don't always return the same list: one miss
            rec["missing_since"] = at           # isn't proof, a second in a row closes the job
        else:
            rec["closed"] = at
            result.closed.append(jid)
    return result
