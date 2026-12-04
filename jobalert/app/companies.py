"""Which companies a run checks, and the person's own changes to the list (FR11, FR12, FR15)."""
import dataclasses
from datetime import date

from ..adapters.board_finder import BoardFinder
from ..domain import CompanySource
from ..domain.companies import match_key


def _with_changes(store, catalog):
    """Every readable company (shared list, then the person's own), with moved boards and tags applied."""
    prefs = store.companies.get()
    moved, tags = prefs.get("boards", {}), prefs.get("tags", {})
    added = [CompanySource(a["name"], a["source"], a["detail"], (), a.get("careers_url", ""))
             for a in prefs.get("added", []) if a.get("source")]
    for c in [*catalog.companies(), *added]:
        if c.name in moved:
            c = dataclasses.replace(c, source=moved[c.name]["source"], detail=moved[c.name]["detail"])
        if c.name in tags:
            c = dataclasses.replace(c, industries=tuple(tags[c.name]))
        yield c


def companies_to_check(store, catalog):
    """What a run reads: not the excluded ones, only those that sponsored the person's field if they
    chose so, and each job source once (legal entities of one employer often share a source: Amazon
    has four), under its first, best-known name."""
    excluded = set(store.companies.get().get("excluded", []))
    any_role = store.settings.get().app.sponsored_any_role
    added = {a["name"] for a in store.companies.get().get("added", [])}
    design = None if any_role else catalog.design_sponsors()
    out, seen = [], set()
    for c in _with_changes(store, catalog):
        if c.name in excluded or (design is not None and c.name not in design and c.name not in added):
            continue
        if (c.source, c.detail) not in seen:
            seen.add((c.source, c.detail))
            out.append(c)
    return out


def industries_of(store, catalog):
    """company name -> its industries, the person's tag edits included."""
    table = {c.name: c.industries for c in _with_changes(store, catalog)}
    return lambda name: table.get(name, ())


def exclude(store, name):
    store.companies.change(lambda d: name in d["excluded"] or d["excluded"].append(name))


def include(store, name):
    store.companies.change(lambda d: d.update(excluded=[n for n in d["excluded"] if n != name]))


def set_defunct(store, name, defunct):
    state = {**store.companies.states().get(name, {}), "defunct": bool(defunct)}
    store.companies.save_states({name: state})


def set_tags(store, name, industries):
    store.companies.change(lambda d: d["tags"].update({name: list(industries)}))


def mark_checked(store, name, day=None):
    """The Check yourself page's "Checked today" button."""
    store.companies.change(lambda d: d["checked"].update({name: day or date.today().isoformat()}))


def add_company(store, catalog, text, finder=None):
    """Add a company by name or careers page address. Returns {"status", "name", ...}:
    added (a board Job Alert can read) | needs_reader (kept on the person's list) | exists | unclear."""
    text = text.strip()
    if not text:
        return {"status": "unclear", "message": "Type a company name or its careers page address."}
    is_url = "." in text and " " not in text
    url = (text if text.startswith(("http://", "https://")) else f"https://{text}") if is_url else ""
    if is_url:
        host = url.split("//", 1)[1].split("/")[0].removeprefix("www.")
        parts = host.split(".")
        name = (parts[-2] if len(parts) > 1 else parts[0]).capitalize()
    else:
        name = text
        url = f"https://www.{match_key(text)}.com/careers" if match_key(text) else ""
    prefs = store.companies.get()
    known = {match_key(n): n for n in [*(c.name for c in catalog.companies()), *(a["name"] for a in prefs["added"])]}
    if match_key(name) in known:
        return {"status": "exists", "name": known[match_key(name)],
                "message": f"{known[match_key(name)]} is already on your list."}
    found = (finder or BoardFinder()).find(CompanySource(name, "", "", (), url)) if url else None
    entry = {"name": name, "careers_url": url, "source": found.source if found else "",
             "detail": found.detail if found else ""}
    store.companies.change(lambda d: d["added"].append(entry))
    if found:
        return {"status": "added", "name": name, "message": f"{name} was added. It's checked from the next run on."}
    return {"status": "needs_reader", "name": name,
            "message": f"{name} was saved, but Job Alert can't read its jobs page yet. "
                       + ("" if is_url else "If you know the careers page address, remove it and add that instead.")}


def remove_added(store, name):
    store.companies.change(lambda d: d.update(added=[a for a in d["added"] if a["name"] != name]))


# ---- companies listed under several legal names --------------------------------------------------
def merge_suggestions(store, rows):
    """Pairs of listed names that use the same website and weren't decided on yet.
    rows: [{"company", "website"}] from the catalog."""
    prefs = store.companies.get()
    decided = {tuple(sorted(p)) for p in prefs["separate"]} | {tuple(sorted(m)) for m in prefs["merges"]}
    merged_away = {m[1] for m in prefs["merges"]}
    first, out = {}, []
    for r in rows:
        site, name = r.get("website"), r["company"]
        if not site or name in merged_away:
            continue
        if site not in first:
            first[site] = name
        elif tuple(sorted((first[site], name))) not in decided:
            out.append({"keep": first[site], "other": name, "website": site})
    return out


def merge(store, keep, other):
    store.companies.change(lambda d: [keep, other] in d["merges"] or d["merges"].append([keep, other]))


def unmerge(store, keep, other):
    store.companies.change(lambda d: d.update(merges=[m for m in d["merges"] if m != [keep, other]]))


def keep_separate(store, a, b):
    store.companies.change(lambda d: d["separate"].append([a, b]))


def shown_names(store):
    """company name -> the name shown for it (merged names show as one company)."""
    table = {other: keep for keep, other in store.companies.get()["merges"]}

    def name_of(name):
        seen = set()
        while name in table and name not in seen:
            seen.add(name)
            name = table[name]
        return name
    return name_of
