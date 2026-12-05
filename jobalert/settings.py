"""
Settings (FR10): the person's whole configuration, as one typed, immutable object.

    Settings.app        AppConfig       (below)
    Settings.filters    FilterConfig    (core/filtering/config.py)
    Settings.scoring    ScoringConfig   (core/scoring/config.py)

Each part's defaults live with the code that uses it. Saved as JSON with the same
sections; unknown keys are refused when changing settings, and skipped (but kept)
when reading saved ones, which may come from a newer version. Nothing secret is ever a setting (NFR2).
"""
import dataclasses
from dataclasses import dataclass

from .core.filtering import FilterConfig
from .core.scoring import ScoringConfig
from .domain.configs import from_dict, to_dict


@dataclass(frozen=True)
class AppConfig:
    fetch_every_hours: float = 2
    window_days: int = 7                 # posted-in-the-last window on the Jobs screen (0: any time)
    email_posted_days: int = 7           # email only jobs posted in the last N days (0: any time; Q3.3)
    description_keep_days: int = 90      # for New and Dismissed jobs (FR14)
    check_yourself_due_days: int = 7     # FR15
    sponsored_any_role: bool = True      # companies that sponsored any role, not only the user's field (FR11)
    storage: str = "local"               # "local" | "github"
    github_repo: str = ""                # "owner/name" of the user's private data repo (GitHub storage)
    email: str = ""
    paused: bool = False
    timezone: str = "UTC"                # the person's time zone, e.g. "America/New_York"
    cloud_from_hour: int = 4             # the daily cloud check may start from this local hour


@dataclass(frozen=True)
class Settings:
    app: AppConfig = AppConfig()
    filters: FilterConfig = FilterConfig()
    scoring: ScoringConfig = ScoringConfig()

    @classmethod
    def from_dict(cls, data, lenient=False, problems=None):
        return from_dict(cls, data, lenient=lenient, problems=problems)

    def to_dict(self):
        return to_dict(self)

    def changed(self, section, **changes):
        """A copy with some values of one section changed, e.g. changed("filters", titles=(...))."""
        current = getattr(self, section)
        updated = from_dict(type(current), {**to_dict(current), **changes})
        return dataclasses.replace(self, **{section: updated})
