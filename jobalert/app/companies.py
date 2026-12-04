"""Which companies a run checks: the catalog, with the person's own changes applied."""
import dataclasses


def companies_to_check(store, catalog):
    """The catalog's companies, minus the person's excluded ones, with boards moved by the
    weekly check applied, and each job source only once (legal entities of one employer often
    share a source: Amazon has four), under its first, best-known name."""
    prefs = store.companies.get()
    excluded, moved = set(prefs.get("excluded", [])), prefs.get("boards", {})
    out, seen = [], set()
    for c in catalog.companies():
        if c.name in excluded:
            continue
        if c.name in moved:
            c = dataclasses.replace(c, source=moved[c.name]["source"], detail=moved[c.name]["detail"])
        if (c.source, c.detail) not in seen:
            seen.add((c.source, c.detail))
            out.append(c)
    return out
