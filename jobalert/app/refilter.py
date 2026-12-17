"""Use case: apply the current filters again to the stored matches (FR4-FR6), so jobs kept by older
rules or settings don't stay in the list.

A job the person has touched (a status or a note) always stays. A job hidden here comes back
if the filters later accept it."""
from ..adapters.readers.text import plain
from ..adapters.storage.jobs_repo import by_newer
from ..core import filtering
from ..domain.keys import job_key
from .rescore import rescore, stored_job


def tidy(store, industries_of=lambda company: ()):
    """Bring jobs stored by older versions up to date: plain-text descriptions, and their fit
    worked out again by this version, once. Returns (descriptions cleaned, jobs labelled)."""
    cleaned = 0
    for company, jid, rec in store.jobs.all():
        if rec.get("matched"):
            text = store.descriptions.get(company, jid)
            if plain(text) != text:
                store.descriptions.save(company, jid, plain(text))
                cleaned += 1
    return cleaned, rescore(store, industries_of, only_unlabelled=True)


def refilter(store):
    """Returns (hidden, returned): how many stored jobs left or came back to the list."""
    config = store.settings.get().filters
    touched = {k for k, v in store.statuses.all().items() if v.get("status") != "New"}
    touched |= {k for k, v in store.notes.all().items() if v.get("text")}
    hidden = returned = 0
    for company in list(store.jobs.companies()):
        changes = {}
        for jid, rec in store.jobs.of_company(company).items():
            if not (rec.get("matched") or rec.get("hidden_reason") or job_key(company, jid) in touched) or by_newer(rec):
                continue          # a newer version (on another computer) judged it: leave it
            result = filtering.check(stored_job(store, company, jid, rec), config)
            keep = result.keep or job_key(company, jid) in touched
            if rec.get("matched") and not keep:
                changes[jid] = {"matched": False, "hidden_reason": result.reasons[-1]}
                hidden += 1
            elif not rec.get("matched") and keep:
                changes[jid] = {"matched": True, "hidden_reason": ""}
                returned += 1
        if changes:
            store.jobs.update(company, changes)
    return hidden, returned
