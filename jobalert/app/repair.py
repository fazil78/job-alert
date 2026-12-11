"""Use case: look again, once, at listed jobs saved before a reader got better (0.2.9).

Jobs are read in full only when first seen, so a job saved by an older version keeps what that
version managed to read: a description run together into one paragraph, or no place or posted
date (pages whose job data the reader missed). Each open, listed job is looked at once more:
    - a one-paragraph description is fetched again and kept if the new one has its sections;
    - a missing place or posted date is looked up again; Workday jobs get their full places.
(0.2.9 did this as REPAIR "1"; 0.2.15 does it again, as "2", for descriptions sent as plain text.)
The job is then marked with REPAIR, so it isn't looked at again. Bump REPAIR when a later reader
fix should be applied to stored jobs too. Only the computer does this: the cloud is often refused.
"""
from ..domain import Job

REPAIR = "2"      # 2 (0.2.15): plain-text descriptions (Autodesk's Markdown) were flattened
ONE_BLOCK_CHARS = 600            # longer than this with no line breaks: run together
FULL_PLACES = ("workday",)       # lists that give a short place name; the job itself says more


def one_block(text):
    return len(text) > ONE_BLOCK_CHARS and text.count("\n") < 3


def repair(store, source, catalog, about, progress=None):
    """Returns (descriptions fixed, places or dates found). about(company, job) -> {locations, posted}."""
    by_name = {c.name: c for c in catalog.companies()}
    texts = places = 0
    for name in list(store.jobs.companies()):
        company = by_name.get(name)
        if company is None:
            continue
        changes = {}
        for jid, r in store.jobs.of_company(name).items():
            if not r.get("matched") or r.get("closed") or r.get("repaired") == REPAIR:
                continue
            job = Job(name, jid, r.get("title", ""), r.get("url", ""), tuple(r.get("locations") or ()), r.get("posted", ""))
            change = {"repaired": REPAIR}
            text = store.descriptions.get(name, jid)
            if one_block(text):
                try:
                    full = source.description(company, job)
                except Exception:
                    full = ""
                if full.count("\n") >= 3 and len(full) >= 0.8 * len(text):
                    store.descriptions.save(name, jid, full)
                    texts += 1
            full_places = company.source in FULL_PLACES
            if not any(job.locations) or not job.posted or full_places:
                found = about(company, job)
                if found.get("locations") and (full_places or not any(job.locations)) \
                        and list(found["locations"]) != list(job.locations):
                    change["locations"] = list(found["locations"])
                if found.get("posted") and not job.posted:
                    change["posted"] = found["posted"]
                places += len(change) > 1
            changes[jid] = change
            if progress:
                progress()
        if changes:
            store.jobs.update(name, changes)
    return texts, places
