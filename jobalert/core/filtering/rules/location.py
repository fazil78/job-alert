"""Location rule (FR5).

At least one of the job's locations must be in an allowed country (optionally narrowed to
states or cities) with an accepted arrangement (remote / hybrid / onsite). Locations are
normalized offline with places.py. Locations that can't be placed (a bare "Remote") follow
`location.unknown` ("keep" by default, Q5.1).
"""
import re

from ....domain import Place
from ..places import COUNTRIES, COUNTRY_CODES, FOREIGN_CITIES, US_CITIES, US_STATES, US_WORDS


_STATE_NAMES = {v.lower(): k for k, v in US_STATES.items()}
_REMOTE = re.compile(r"\b(remote|anywhere|work from home|wfh|distributed|virtual)\b", re.I)
_HYBRID = re.compile(r"\bhybrid\b", re.I)
_ONSITE = re.compile(r"\b(on-?site|in[- ]office|in[- ]person)\b", re.I)


def _arrangement(raw):
    if _ONSITE.search(raw):
        return "onsite"
    return "remote" if _REMOTE.search(raw) else "hybrid" if _HYBRID.search(raw) else "onsite"


def _country(raw, parts):
    country = None
    for p in parts:
        if p in US_WORDS or p.replace(" ", "") in ("usa", "us"):
            country = "US"
        elif p in COUNTRIES or p in FOREIGN_CITIES or p in COUNTRY_CODES and p.upper() in raw:
            country = country or "other"
    code = re.search(r",\s*([a-z]{2})$", raw.strip())       # "Campinas, SP, br": a country code in small letters
    if code:
        return "US" if code.group(1) == "us" else "other"
    if re.search(r"\b(united states|u\.s\.a?\.?|usa)\b", raw.lower()) or re.search(r"\bUS\b", raw):
        country = "US"
    return country


def place_of(loc):
    """Normalize one location string to a Place."""
    raw = loc or ""
    raw = re.sub(r"\s*(\boffice|-HQ|\bHQ|\bheadquarters)\b\s*", "", raw, flags=re.I)   # "San Francisco Office"
    raw = re.sub(r"\bnationwide\b", "United States", raw, flags=re.I)
    raw = re.sub(r"(?<=[A-Za-z]) ([A-Z]{2})$", r", \1", raw)                              # "Boston MA"
    tail = raw.lower().split()
    for n in (2, 1):                                                                       # "Xiamen China", "Cincinnati Ohio"
        last = " ".join(tail[-n:])
        if len(tail) > n and "," not in raw and (last in _STATE_NAMES or last in COUNTRIES):
            raw = raw[:len(raw.rstrip()) - len(last)].rstrip() + ", " + last
            break
    parts = [p.strip(" .()") for p in re.split(r"[,;/|()\-–]| - ", raw.lower()) if p.strip(" .()")]
    country = _country(raw, parts)
    state = city = None
    upper_codes = set(re.findall(r"\b([A-Z]{2})\b", raw))      # state codes are written in capitals
    for p in parts:
        if len(p) == 2 and p.upper() in US_STATES and p.upper() in upper_codes and country != "other":
            state = state or p.upper()
        elif p in _STATE_NAMES:
            state = state or _STATE_NAMES[p]
        elif p in US_CITIES and country != "other":
            city = city or p
            state = state or US_CITIES[p]
    if state and country is None:
        country = "US"
    padded = " " + raw.lower().replace("_", " ") + " "
    if country is None and any(f" {c} " in padded for c in FOREIGN_CITIES):
        country = "other"
    return Place(country, state, city, _arrangement(raw))


def places_of_job(job):
    """Places for a job. One string can hold several places
    ("San Francisco, CA; New York, NY"); some boards put the place only in the title."""
    places = [place_of(part) for loc in (job.locations or []) if loc
              for part in re.split(r";|\s\|\s|\n", loc) if part.strip()]
    if not places:
        m = re.search(r"\b(remote|hybrid)\b[^.\n]{0,40}", job.title + " " + (job.description or "")[:300], re.I)
        if m:
            places = [place_of(m.group(0))]
    return places


def location_ok(places, config):
    """(ok, reason) for a job's places against the LocationConfig."""
    countries = {c.upper() for c in config.countries}
    states = {s.upper() for s in config.states}
    cities = {c.lower() for c in config.cities}
    unknown_ok = config.unknown == "keep"
    if not places:
        return unknown_ok, "no location given"
    saw_unknown = False
    for p in places:
        if p.arrangement not in config.arrangements:
            continue
        if p.country is None:
            saw_unknown = True
            continue
        if p.country not in countries and not ("OTHER" in countries and p.country == "other"):
            continue
        if p.arrangement == "remote" or (not states and not cities):
            return True, f"{p.arrangement} in {p.country}"
        if p.state in states or (p.city or "") in cities:
            return True, f"{p.arrangement} in {p.city or p.state}"
    if saw_unknown:
        return unknown_ok, "location can't be placed (e.g. a bare 'Remote')"
    return False, "outside your locations"


def apply(result, config):
    result.places = places_of_job(result.job)
    ok, why = location_ok(result.places, config.location)
    (result.note if ok else result.drop)(why)
