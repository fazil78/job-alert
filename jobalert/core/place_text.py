"""How a job's places are shown (job list, details, emails, CSV).

Some boards give short codes, and repeat a place once per office in it: Autodesk's Eightfold
gives ["TX,US", "TX,US", "CO,US", "MA,US"]. Shown as they are, that reads "TX,US; TX,US and 2
more". Here state codes are spelled out and repeats dropped: "Texas, US; Colorado, US and 1 more".
Lists and emails show only the state and country: a full office address like "1000 Nicollet
Mall, Minneapolis, MN 55403-2542, United States of America" becomes "Minnesota, US". The job's
own page and the CSV keep the whole address.
The stored places are left as the board gave them (the location rule reads those).
"""
import re

from .filtering.places import COUNTRIES, US_CITIES, US_STATES, US_WORDS

_STATE_NAMES = {name.lower(): name for name in US_STATES.values()}
_CODE_OF = {}
for _code, _name in US_STATES.items():
    _CODE_OF.setdefault(_name.lower(), _code)      # "Washington" is WA, not DC
_ZIP = re.compile(r"^([A-Za-z]{2})\s+\d{5}(?:-\d{4})?$")

_STATE_CODE = re.compile(r"^\s*([A-Z]{2})\s*,\s*(US|USA)\s*$")


def readable(place):
    m = _STATE_CODE.match(place or "")
    if m and m.group(1) in US_STATES:
        return f"{US_STATES[m.group(1)]}, US"
    return re.sub(r"\s*,\s*", ", ", (place or "").strip())


_SPLIT = re.compile(r"\s*(?:,|\s-\s|\||/|\(|\))\s*")
_US_THEN_STATE = re.compile(r"^(?:US|USA)\s+([A-Z]{2})\b")
_CITY_KEYS = sorted((k for k in US_CITIES if len(k) >= 4), key=len, reverse=True)


def _city_key(part):
    """A US city at the start of `part` ("San Francisco Office", "Austin Domain 11") -> its key."""
    low = part.lower()
    if low in US_CITIES:
        return low
    return next((k for k in _CITY_KEYS if re.match(re.escape(k) + r"(?![a-z])", low)), "")


_NOISE = {"hybrid", "nationwide", "onsite", "on-site", "office", "hq", "campus"}


def short(place):
    """City, state and country, without street addresses: "Minneapolis, MN, US". No city:
    "Minnesota, US". Outside the US: "Bangalore, India". "Remote" stays "Remote" (", US" when it
    says so). Anything else keeps its words without street numbers or "Corp" ("Albany")."""
    parts = [p for p in _SPLIT.split((place or "").strip()) if p]
    if len(parts) == 2 and all(re.fullmatch(r"[A-Z]{2}", p) for p in parts) and parts[1] != "US":
        return ", ".join(parts)                     # "ON,CA": a province code and a country code
    code = country = city = ""
    us = remote = False
    for n, p in enumerate(parts):
        z = _ZIP.match(p)
        up, low = (z.group(1) if z else p).upper(), p.lower()
        words = set(low.replace("-", " ").split())
        if up in US_STATES and (len(p) == 2 or z):
            code = code or up
        elif low in _STATE_NAMES and not ((n == 0 or code) and low in US_CITIES and len(parts) > 1):
            code = code or _CODE_OF[low]
        elif _US_THEN_STATE.match(p) and _US_THEN_STATE.match(p).group(1) in US_STATES:
            code, us = code or _US_THEN_STATE.match(p).group(1), True
        elif low in COUNTRIES:
            country = country or p
        elif low in US_WORDS or words & {"us", "usa"} or "remote" in words:
            us = us or low in US_WORDS or bool(words & {"us", "usa"})
            remote = remote or "remote" in words
        elif not city and not any(ch.isdigit() for ch in p) and not p.endswith("Corp") and low not in _NOISE:
            key = _city_key(p)
            city = p[:len(key)] if key and low != key else p
        elif not city and any(ch.isdigit() for ch in p) and _city_key(p) and n == 0:
            key = _city_key(p)
            city = p[:len(key)]
    if not code and not country and city and _city_key(city):
        code = US_CITIES[_city_key(city)]
    if city.isupper() and len(city) > 3:
        city = city.title()                         # "CINCINNATI" -> "Cincinnati"
    if code:
        return f"{city}, {code}, US" if city else f"{US_STATES[code]}, US"
    if country:
        return ", ".join(x for x in (city, "US" if us else "", country) if x)
    if remote:
        return "Remote, US" if us else "Remote"
    if us and not city:
        return "US"
    return city or readable(place)


def readable_places(places, whole=False):
    """The places to show, in order, each once: just state and country, or (whole) the full
    place with state codes spelled out."""
    out, seen = [], set()
    for p in [x for place in places or () for x in (place or "").split(";")]:   # some boards list several in one
        text = readable(p) if whole else short(p)
        if text and text.lower() not in seen:
            seen.add(text.lower())
            out.append(text)
    return out
