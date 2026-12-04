"""
Filtering (FR4, FR5, FR6, FR11): decide which jobs are kept, and why.

Interface:
    apply(jobs: list[Job], config: FilterConfig) -> list[FilteredJob]
    title_matches(jobs, config) -> list[Job]   the cheap title-only pre-check
    FilterConfig                       typed settings with their defaults (config.py)

Each FilteredJob says keep/drop with plain-English reasons, plus tags, years asked for,
normalized places and whether it's ranked lower. Pure: no I/O.

Inside: rules/ (one module per rule, same interface), engine.py (runs them in order),
places.py (offline place names), wording.py (word matching).
"""
from .config import FilterConfig, LocationConfig, SponsorshipConfig
from .engine import apply, check, title_matches

__all__ = ["apply", "check", "title_matches", "FilterConfig", "LocationConfig", "SponsorshipConfig"]
