"""Use case: re-score stored jobs after the user changes their word lists (FR7)."""
from datetime import timedelta

from ..adapters.storage.jobs_repo import THIS, by_newer
from ..core import scoring
from ..domain import FilteredJob, Job
from ..domain.timeutil import now_iso, parse_iso


def stored_job(store, company, job_id, rec):
    return Job(company, job_id, rec.get("title", ""), rec.get("url", ""), rec.get("locations", ()),
               rec.get("posted", ""), store.descriptions.get(company, job_id), rec.get("requisition_id", ""))


def rescore(store, industries_of=lambda company: (), progress=None, now=None, only_unlabelled=False):
    """Re-score matched jobs first seen within the user's window and save the scores.

    store            a Store (jobalert.adapters.storage) or anything with the same ports
    industries_of    company name -> its industry tags
    progress         called as progress(done, total) after each company (the app's progress bar)
    only_unlabelled  only the jobs stored by an older version (no fit label, or worked out by an
                     older version: domain.versions), however old; each is then marked as done
    Jobs worked out by a newer version (on another computer) are left as they are.
    Returns the number of jobs re-scored."""
    settings = store.settings.get()
    since = parse_iso(now or now_iso()) - timedelta(days=settings.app.window_days or 36500)
    companies = list(store.jobs.companies())
    count = 0
    for i, company in enumerate(companies, 1):
        recent = [FilteredJob(stored_job(store, company, jid, rec), rank_lower=rec.get("rank_lower", False),
                              reasons=list(rec.get("filter_reasons", [])))
                  for jid, rec in store.jobs.of_company(company).items()
                  if rec.get("matched") and not by_newer(rec) and (
                      _older(rec) if only_unlabelled
                      else parse_iso(rec.get("matched_at") or rec["first_seen"]) >= since)]
        scored = scoring.rank(recent, settings.scoring, industries_of)
        if scored:
            done = {"by": THIS} if only_unlabelled else {}
            store.jobs.update(company, {s.job.job_id: {"fit_label": s.label, "fit_reason": s.reason,
                                                       "score": s.score, "low_score": s.low,
                                                       "score_why": s.explain(), **done} for s in scored})
            count += len(scored)
        if progress:
            progress(i, len(companies))
    return count


def _older(rec):
    """Stored by an older version: no fit label yet, or worked out by an older version."""
    return not rec.get("fit_label") or rec.get("by") != THIS
