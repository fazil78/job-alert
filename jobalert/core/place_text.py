"""How a job's places are shown (job list, details, emails, CSV).

Some boards give short codes, and repeat a place once per office in it: Autodesk's Eightfold
gives ["TX,US", "TX,US", "CO,US", "MA,US"]. Shown as they are, that reads "TX,US; TX,US and 2
more". Here state codes are spelled out and repeats dropped: "Texas, US; Colorado, US and 1 more".
The stored places are left as the board gave them (the location rule reads those).
"""
import re

from .filtering.places import US_STATES

_STATE_CODE = re.compile(r"^\s*([A-Z]{2})\s*,\s*(US|USA)\s*$")


def readable(place):
    m = _STATE_CODE.match(place or "")
    if m and m.group(1) in US_STATES:
        return f"{US_STATES[m.group(1)]}, US"
    return re.sub(r"\s*,\s*", ", ", (place or "").strip())


def readable_places(places):
    """The places to show, in order, spelled out, each once."""
    out, seen = [], set()
    for p in places or ():
        text = readable(p)
        if text and text.lower() not in seen:
            seen.add(text.lower())
            out.append(text)
    return out
