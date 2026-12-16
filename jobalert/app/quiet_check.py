"""Use case: the weekly quiet-company check (FR12).

Companies with no new job for 14 days (core.health.quiet_due) get their careers page re-read,
because a company can move to a new board and leave the old one up:
- the page points to a different board that works   -> switched to it automatically
- the page points to the same board                 -> unchanged (just quiet)
- no readable board on the page (many pages build their links in a browser): the current
  board is asked directly; if it still returns jobs the company is just quiet, otherwise it
  needs a reader
- the site says "too many requests"                  -> tried again next week
A company that had been failing and now reads fine loses its failed days, so it's no longer
listed as "couldn't be checked" (no need to wait for the next full check).
The "Full check" button runs this for every company now, and the per-company button for one.
"""
from dataclasses import dataclass, field, replace

from ..core import health
from ..core.health import CompanyHealth
from ..domain.errors import RateLimited
from ..domain.timeutil import now_iso
from .companies import companies_to_check


@dataclass
class QuietReport:
    checked: list = field(default_factory=list)
    moved: dict = field(default_factory=dict)          # company -> "source detail" it moved to
    needs_reader: list = field(default_factory=list)   # careers page points to no board we can read
    unchanged: list = field(default_factory=list)
    skipped: list = field(default_factory=list)        # rate-limited: tried again next week
    working_again: list = field(default_factory=list)  # had been failing; reads fine now


def _still_works(source, company):
    try:
        return bool(source.fetch(company, [""]))
    except RateLimited:
        raise
    except Exception:
        return False


def quiet_check(store, catalog, finder, source, now=None, only=None, everyone=False, progress=None):
    """finder: BoardFinder; source: JobSource (to ask the current board).
    only: company names to check (per-company button); everyone: the Full check button."""
    at = now or now_iso()
    companies = {c.name: c for c in companies_to_check(store, catalog)}
    states = store.companies.states()
    healths = {n: CompanyHealth.from_dict(states.get(n)) for n in companies}
    if only:
        names = [n for n in only if n in companies]
    elif everyone:
        names = sorted(companies)
    else:
        names = health.quiet_due(healths, at)
    report, updated, moves = QuietReport(), {}, {}
    for i, name in enumerate(names, 1):
        company = companies[name]
        try:
            found = finder.find(company)
            works = _still_works(source, company) if found is None else None
            if found is not None and (healths[name].failed_days or healths[name].skipped_days):
                works = _still_works(source, replace(company, source=found.source, detail=found.detail))
        except RateLimited:
            report.skipped.append(name)
            if progress:
                progress(i, len(names), f"{name} (too many requests: tried next week)")
            continue
        h = healths[name]
        h.last_quiet_check = at
        if found is None and works:
            h.needs_reader = False
            report.unchanged.append(name)
        elif found is None:
            h.needs_reader = True
            report.needs_reader.append(name)
        elif (found.source, found.detail) != (company.source, company.detail):
            h.needs_reader = False
            moves[name] = {"source": found.source, "detail": found.detail}
            report.moved[name] = f"{found.source} {found.detail}"
        else:
            h.needs_reader = False
            report.unchanged.append(name)
        if works and (h.failed_days or h.skipped_days):      # it reads now: no longer "couldn't be checked"
            h.failed_days, h.skipped_days = [], []
            report.working_again.append(name)
        updated[name] = h.to_dict()
        report.checked.append(name)
        if progress:
            progress(i, len(names), name)
    store.companies.save_states(updated)
    if moves:
        store.companies.change(lambda data: data.setdefault("boards", {}).update(moves))
    return report
