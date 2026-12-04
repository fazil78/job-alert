"""US-only search at the job site (FR5), for the sites that offer it.

It's a helper, not the judge: the location filter still checks every job. A site that has no
such choice, or whose US search fails, is searched without it. A reader passes a function that
runs one search with or without the US choice:

    return us_only(slug, query, find_choice, search)

find_choice(query) -> whatever selects the US at this site, or None. Sites name it differently,
so it's looked up once per site and remembered while the program runs.
search(choice)     -> list[Job]; choice None means a search without it.
"""
from . import limits
from .. import http

US_NAMES = {"united states", "united states of america", "usa", "us"}

_known = {}      # site -> choice


def is_us(name):
    return str(name or "").strip().lower() in US_NAMES


def forget():
    _known.clear()


def us_only(site, query, find_choice, search):
    """Jobs for a query, US only where the site can. An empty query (is this site alive at
    all?) is never narrowed."""
    if not (limits.US_ONLY and query):
        return search(None)
    choice = _known.get(site)
    try:
        if choice is None:
            choice = find_choice(query)
            if choice is None:
                return search(None)
            _known[site] = choice
        return search(choice)
    except (http.RequestError, ValueError, KeyError):
        if choice is None:
            raise
        _known.pop(site, None)          # the site changed its choices: search without them
        return search(None)
