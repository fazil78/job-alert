"""Use case: one check run (FR3, FR12, NFR1) — fetch every company, find new matching jobs,
score them, record everything, and report what the email should say.

Flow:
    paused? -> internet reachable? -> fetch companies (in parallel)
    -> per company: reconcile with stored jobs, title pre-check on new jobs, fetch their
       descriptions, filter, score, store -> update company health -> record the run.
"""
import dataclasses
import hashlib
import json
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field

from .. import __version__
from ..adapters import pace
from ..adapters.http import failure_kind
from ..core import filtering, health, lifecycle, scoring
from ..core.sync import merge_job_record
from ..core.health import FAILED, OK, SKIPPED, CompanyHealth
from ..domain.configs import to_dict
from ..domain import Job
from ..domain.errors import RateLimited
from ..domain.keys import job_key
from ..domain.timeutil import now_iso
from .companies import companies_to_check, industries_of
from .quiet_check import quiet_check
from .refilter import refilter, tidy
from .repair import FULL_PLACES, repair

WORKERS = 8                # half of them for platforms many companies share (SHARED_HOSTS)
SHARED_HOSTS = {"workday"}     # sources where one refusal means the whole platform is refusing this computer
SHARED_BOARDS = {"workday", "greenhouse", "oracle", "lever", "ashby", "smartrecruiters", "icims", "workable", "ukg"}
HEARTBEAT_SECONDS = 30     # report which companies are still being fetched this often
RETRY_PAUSE = 30           # seconds before companies that failed or were refused get their second try
SLEPT_SECONDS = 20         # a longer gap between the clock and the time awake: the computer slept
SUMMARY_CHARS = 600        # shorter descriptions are teasers (Oracle, Phenom...): fetch the full one


@dataclass
class RunReport:
    started: str
    where: str = "laptop"
    status: str = "ok"            # ok | paused | offline | connection_failure
    new_matches: list = field(default_factory=list)    # list[ScoredJob], best first, excluding low scores
    low_score: list = field(default_factory=list)      # new matches below the low-score line
    checked: int = 0
    failed: dict = field(default_factory=dict)          # company -> error text (it failed twice)
    failed_why: dict = field(default_factory=dict)      # company -> (kind of failure, job board)
    recovered: int = 0                                  # failed or refused at first, read on the second try
    skipped: list = field(default_factory=list)         # rate-limited this run, twice (not a failure)
    skipped_board: dict = field(default_factory=dict)   # company -> job board, for those
    broken: list = field(default_factory=list)          # companies now broken (3+ failed days)
    returned: list = field(default_factory=list)        # defunct companies that work again
    first_fetch: list = field(default_factory=list)     # companies fetched for the first time (Q3.1)
    quiet: object = None                                # QuietReport, when the weekly check ran
    finished: str = ""
    only: list = field(default_factory=list)            # Re-check: just these companies

    def summary(self):
        out = {"version": __version__, "status": self.status, "checked": self.checked, "new": len(self.new_matches),
               "low_score": len(self.low_score), "failed": len(self.failed), "skipped": len(self.skipped),
               "broken": len(self.broken)}
        if self.finished:                 # "at" is when it started; a check paused by sleep finishes much later
            out["finished"] = self.finished
        if self.only:
            out["only"] = list(self.only)
        if self.skipped:
            out["skipped_names"] = sorted(self.skipped)
            boards = {}
            for name in out["skipped_names"]:
                board = self.skipped_board.get(name, "")
                boards.setdefault(board if board in SHARED_BOARDS else "", []).append(name)
            out["skipped_why"] = [{**({"board": b} if b else {}), "names": n}
                                  for b, n in sorted(boards.items(), key=lambda x: -len(x[1]))]
        if self.failed:
            out["failed_names"] = sorted(self.failed)
            out["failed_why"] = self._why()
        if self.recovered:
            out["recovered"] = self.recovered
        return out

    def _why(self):
        """The failures by reason, most companies first. A reason shared by several companies on one
        job board names the board: then it's the board's problem, not each company's."""
        kinds = {}
        for name in sorted(self.failed):
            kind, board = self.failed_why.get(name, ("unexpected", ""))
            kinds.setdefault(kind, {}).setdefault(board, []).append(name)
        out = []
        for kind, boards in kinds.items():
            alone = []
            for board, names in boards.items():
                if board in SHARED_BOARDS and len(names) >= 3 and kind != "asleep":
                    out.append({"why": kind, "board": board, "names": names})
                else:
                    alone += names
            if alone:
                out.append({"why": kind, "names": sorted(alone)})
        for group in out:
            group["error"] = self.failed[group["names"][0]]
        return sorted(out, key=lambda g: -len(g["names"]))


@dataclass
class _Fetched:
    company: object
    outcome: str
    error: str = ""
    kind: str = ""              # why it failed: see http.failure_kind, or "asleep"
    reconciliation: object = None
    read: dict = None           # the company's stored jobs when it was fetched
    pages: dict = field(default_factory=dict)           # job id -> {locations, posted} for a job stored without them
    candidates: list = field(default_factory=list)      # new jobs whose title matched, with descriptions


JUDGING = ".2"      # change it to have every job that was left out judged again, once
                    # (2: jobs whose title was edited before 0.2.20, which were never judged again)


def filters_mark(config):
    """A short fingerprint of the filter settings: a job judged under other settings is judged again."""
    return hashlib.sha256(json.dumps(to_dict(config), sort_keys=True).encode()).hexdigest()[:8] + JUDGING


def _fetch_company(company, titles, store, source, filter_config, at, refused=None, checked_before=False):
    """Network work for one company (runs in a worker thread): fetch, reconcile, describe.
    refused: a set of shared platforms that already refused this run (None: never give up early)."""
    if refused is not None and company.source in refused:
        return _Fetched(company, SKIPPED, f"{company.source} refused earlier in this run")
    stored = store.jobs.of_company(company.name)
    seen_urls = frozenset(r.get("url", "") for r in stored.values())
    clock, awake = time.time(), time.monotonic()
    try:
        jobs = source.fetch(company, titles, seen_urls)
    except RateLimited as e:
        if refused is not None and company.source in SHARED_HOSTS:
            refused.add(company.source)
        return _Fetched(company, SKIPPED, str(e))
    except Exception as e:   # one company failing never stops the run (NFR4)
        slept = (time.time() - clock) - (time.monotonic() - awake) > SLEPT_SECONDS     # monotonic stops in sleep
        return _Fetched(company, FAILED, f"{type(e).__name__}: {e}"[:200], "asleep" if slept else failure_kind(e))
    rec = lifecycle.reconcile(stored, jobs, at, checked_before)
    mark = filters_mark(filter_config)
    new = set(rec.new)
    again = {jid for jid, r in rec.records.items() if not r.get("matched") and not r.get("hidden_reason")
             and r.get("judged", mark) != mark}
    candidates = []
    for job in filtering.title_matches([j for j in jobs if j.job_id in new | again], filter_config):
        if len(job.description) < SUMMARY_CHARS:
            try:
                full = source.description(company, job)
                if len(full) > len(job.description):
                    job = dataclasses.replace(job, description=full)
            except Exception:
                pass      # keep the job with what it has; the filters treat no years as "no years stated"
        full_places = company.source in FULL_PLACES      # the list gives a short name; the job's page says more
        if not any(job.locations) or not job.posted or full_places:
            found = _about(company, job, source)
            places = tuple(found.get("locations") or ())
            job = dataclasses.replace(job, locations=places if full_places and places
                                      else tuple(x for x in job.locations if x) or places,
                                      posted=job.posted or found.get("posted") or "")
        candidates.append(job)
    listed = {j.job_id: j for j in jobs}
    pages = {}
    for jid, r in rec.records.items():      # jobs kept earlier without a place or posted date: look once
        if r.get("matched") and not r.get("closed") and not r.get("page_looked") and (
                not any(r.get("locations") or ()) and not r.get("place_looked") or not r.get("posted")):
            job = listed.get(jid) or Job(company.name, jid, r.get("title", ""), r.get("url", ""))
            found = {"locations": [x for x in job.locations if x], "posted": job.posted}
            if not found["locations"] or not found["posted"]:
                page = _about(company, job, source)
                found = {k: found[k] or page.get(k) for k in found}
            pages[jid] = found
    return _Fetched(company, OK, reconciliation=rec, read=stored, candidates=candidates, pages=pages)


def _about(company, job, source):
    """A job's place and posted date from its own page; empty if they can't be found."""
    try:
        return source.about(company, job) or {}
    except Exception:
        return {}


def _record_company(store, settings, fetched, at, statuses):
    """Filter, score and store one successfully fetched company. Returns its ScoredJobs."""
    company, rec = fetched.company, fetched.reconciliation
    filtered = filtering.apply(fetched.candidates, settings.filters)
    scored = scoring.rank(filtered, settings.scoring, lambda _: company.industries)
    mark, again = filters_mark(settings.filters), set(rec.records) - set(rec.new)
    settings_mark = mark.split(".")[0]       # judged before under these same settings: its title changed
    retitled = {jid for jid in again if rec.records[jid].get("judged", mark).split(".")[0] in ("", settings_mark)}
    for jid, found in fetched.pages.items():
        r = rec.records[jid]
        r["page_looked"] = at
        if found.get("locations") and not any(r.get("locations") or ()):
            r["locations"] = list(found["locations"])
        if found.get("posted") and not r.get("posted"):
            r["posted"] = found["posted"]
    for r in rec.records.values():
        if not r.get("matched"):
            r["judged"] = mark
    for f in filtered:
        if not f.keep:                           # if another computer lets it in and emails it, the Jobs page says why
            rec.records[f.job.job_id]["left_out"] = f.reasons[-1]
    others = {jid: r for jid, r in rec.records.items() if jid not in rec.new}
    for s in scored:
        job, f = s.job, s.filtered
        hint = lifecycle.repost_hint(job, others, lambda jid: statuses.get(job_key(company.name, jid)))
        rec.records[job.job_id].update(
            matched=True, locations=list(job.locations), posted=job.posted, requisition_id=job.requisition_id,
            fit_label=s.label, fit_reason=s.reason,                         # what lists and emails show
            score=s.score, low_score=s.low, score_why=s.explain(),          # the job's details
            tags=list(f.tags), rank_lower=f.rank_lower, filter_reasons=list(f.reasons),
            repost_hint=hint, shown_because_new_company=rec.first_fetch)
        rec.records[job.job_id].pop("judged", None)
        rec.records[job.job_id].pop("left_out", None)
        if job.job_id in again:
            rec.records[job.job_id].update(                # an old posting let in by a new title or new settings
                matched_at=at, matched_why="title" if job.job_id in retitled else "search")
        if job.description:
            store.descriptions.save(company.name, job.job_id, job.description)
    store.jobs.save(company.name, rec.records, read=fetched.read, combine=merge_job_record)   # a sync may have run since
    return scored


class _Only:
    """The catalog, narrowed to some companies (Re-check)."""
    def __init__(self, catalog, names):
        self.catalog, self.names = catalog, set(names)

    def companies(self):
        return [c for c in self.catalog.companies() if c.name in self.names]


def run_check(store, source, catalog, connectivity, where="laptop", now=None, limit=None, progress=None,
              finder=None, only=None):
    """One check run.

    progress(done, total, company, outcome, still_running, seconds) is called after each
    company, and every HEARTBEAT_SECONDS while waiting (then company is None, outcome "waiting").
    finder: a BoardFinder; when given, quiet companies that are due are re-checked at the end.
    only: company names: the Re-check button. Everything a check does, for just these companies;
    it doesn't count as the scheduled check (runs.record), and the weekly quiet check is left out."""
    at = now or now_iso()
    report = RunReport(started=at, where=where, only=sorted(only or []))
    settings = store.settings.get()
    if settings.app.paused:
        report.status = "paused"
        return _finish(store, report)
    if not connectivity.online():
        report.status = "offline"      # the user's connection: no company's failure count changes
        return _finish(store, report)

    tidy(store, industries_of(store, catalog))
    if where == "laptop":              # jobs saved before a reader got better: looked at again, once
        repair(store, source, _Only(catalog, only) if only else catalog, lambda c, j: _about(c, j, source))
    refilter(store)                    # an update may have changed the rules since these were stored
    companies = companies_to_check(store, catalog)[:limit]
    if only:
        companies = [c for c in companies if c.name in set(only)]
    titles = list(settings.filters.titles)
    statuses = {k: (v.get("status"), v.get("at", "")) for k, v in store.statuses.all().items()}
    states = store.companies.states()
    healths = {c.name: CompanyHealth.from_dict(states.get(c.name)) for c in companies}
    companies.sort(key=lambda c: healths[c.name].last_ok)      # unread the longest first: a stopped or refused check catches up

    # Fetch in parallel; save each successful company as soon as it's done, so a stopped run
    # keeps its work. Failures are only counted at the end, once we know whether the whole
    # run was a connection failure.
    outcomes, failures, new_scored, updated_health, placed = {}, {}, [], {}, 0
    t0 = time.time()
    pace.patience(pace.SHORT_PATIENCE if only or where == "cloud" else pace.PATIENCE)
    refused = set() if where == "cloud" else None          # the cloud stops asking a platform that refuses it

    def fetch_all(batch, done_count=0, again=False):
        """Fetch a batch, recording each company as it finishes."""
        nonlocal placed, new_scored
        pending = {(shared if c.source in SHARED_HOSTS else pool).submit(_fetch_company, c, titles, store, source, settings.filters, at, refused,
                               bool(healths[c.name].last_ok)): c.name
                   for c in batch}
        while pending:
            finished, _ = wait(pending, timeout=HEARTBEAT_SECONDS, return_when=FIRST_COMPLETED)
            if not finished and progress:
                progress(done_count, len(companies), None, "waiting", sorted(pending.values()),
                         time.time() - t0)
            for fut in finished:
                pending.pop(fut)
                f = fut.result()
                outcomes[f.company.name] = f.outcome
                if not again:
                    done_count += 1
                    report.checked += 1
                if f.outcome == OK:
                    if again:
                        report.recovered += 1
                    placed += len(f.pages)
                    scored = _record_company(store, settings, f, at, statuses)
                    h, event = health.apply_outcome(healths[f.company.name], OK, at,
                                                    found_new=bool(f.reconciliation.new))
                    updated_health[f.company.name] = h.to_dict()
                    if event == "returned":
                        report.returned.append(f.company.name)
                    if f.reconciliation.first_fetch:
                        report.first_fetch.append(f.company.name)
                    if not h.defunct:       # defunct companies are still checked but left out of emails
                        new_scored += scored
                elif f.outcome == SKIPPED:
                    report.skipped.append(f.company.name)
                    report.skipped_board[f.company.name] = f.company.source
                else:
                    failures[f.company.name] = f
                if progress and not again:
                    progress(done_count, len(companies), f.company.name, f.outcome, sorted(pending.values()),
                             time.time() - t0)

    half = max(1, WORKERS // 2)        # a slow or refusing Workday never holds up the other companies
    with ThreadPoolExecutor(half) as shared, ThreadPoolExecutor(max(1, WORKERS - half)) as pool:
        fetch_all(companies)
        # a site's bad moment, the computer slept, or too many requests: one more try (the cloud is simply refused)
        retry = [c for c in companies if c.name in failures or c.name in report.skipped and where != "cloud"]
        if retry and connectivity.online():
            time.sleep(min(RETRY_PAUSE, 5) if only else RETRY_PAUSE)     # Re-check: someone is waiting
            pace.second_chance()
            again = {c.name for c in retry}
            report.skipped = [n for n in report.skipped if n not in again]
            failures.clear()
            fetch_all(retry, done_count=len(companies), again=True)
    report.failed = {n: f.error for n, f in failures.items()}
    report.failed_why = {n: (f.kind, f.company.source) for n, f in failures.items()}

    if placed:
        refilter(store)                # some of them turn out to be elsewhere

    if where == "laptop":              # the cloud is refused every time; this computer shouldn't be
        for name in report.skipped:
            updated_health[name] = health.note_refusal(healths[name], at).to_dict()
    if only:
        pass      # a Re-check says what happened; only full checks count failures
    elif health.is_connection_failure(outcomes):
        report.status = "connection_failure"      # the user's connection: failure counts don't change
    else:
        for name in failures:
            h, _ = health.apply_outcome(healths[name], FAILED, at)
            updated_health[name] = h.to_dict()
    store.companies.save_states(updated_health)
    checked = {c.name for c in companies_to_check(store, catalog)}    # not ones moved to Check yourself
    report.broken = sorted(n for n, d in store.companies.states().items()
                           if n in checked and CompanyHealth.from_dict(d).broken)

    if finder is not None and report.status == "ok" and not only:     # the weekly quiet-company check, for those due
        report.quiet = quiet_check(store, catalog, finder, source, now=at)

    ranked = lifecycle.merge_by_requisition(sorted(new_scored, key=lambda s: s.score, reverse=True))
    report.new_matches = [s for s in ranked if not s.low]
    report.low_score = [s for s in ranked if s.low]
    return _finish(store, report)


def _finish(store, report):
    report.finished = now_iso()
    store.runs.record(report.where, report.summary(), at=report.started)
    return report
