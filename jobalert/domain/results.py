"""What the core returns: a filtered job, and a scored job."""
from dataclasses import dataclass, field

from .job import Job


@dataclass(frozen=True)
class Place:
    """One normalized location. country is "US", "other" or None (couldn't tell)."""
    country: str = None
    state: str = None
    city: str = None
    arrangement: str = "onsite"   # "remote" | "hybrid" | "onsite"


@dataclass
class FilteredJob:
    """A job after the filters: kept or dropped, with the reasons why (shown in the app)."""
    job: Job
    keep: bool = True
    reasons: list = field(default_factory=list)
    tags: list = field(default_factory=list)       # e.g. "Says it can't sponsor"
    rank_lower: bool = False                       # kept, but scored lower (e.g. "Lead", no years stated)
    years: tuple = None                            # (min, max) years asked for; max None means "N+"
    places: list = field(default_factory=list)     # list[Place]

    def note(self, reason):
        self.reasons.append(reason)

    def drop(self, reason):
        self.keep = False
        self.reasons.append(reason)


@dataclass
class ScoredJob:
    """A kept job with its score and the breakdown behind it."""
    job: Job
    score: float
    low: bool                                      # below the low-score line: goes to the Low score list
    breakdown: list = field(default_factory=list)  # [(label, points)]
    fit_found: list = field(default_factory=list)
    common_found: list = field(default_factory=list)
    filtered: FilteredJob = None                   # the filter result it came from
    extra_locations: list = field(default_factory=list)   # from duplicate postings merged into this one
    merged_ids: list = field(default_factory=list)        # job ids of those duplicates
    label: str = ""          # what lists and emails show: "Strong fit" | "Good fit" | "Fair fit" | "Low score"
    reason: str = ""         # one plain line, e.g. "Matches payments, design systems · Finance (your #1 industry)"

    def explain(self):
        """The full breakdown for the job's details: filter reasons, words found, every point, the score."""
        out = []
        if self.filtered:
            out += self.filtered.reasons
        if self.fit_found:
            out.append("Fit words found: " + ", ".join(self.fit_found))
        if self.common_found:
            out.append("Common words found: " + ", ".join(self.common_found))
        out += [f"{label}: {'+' if p > 0 else ''}{p:g}" for label, p in self.breakdown]
        out.append(f"Score: {self.score:g} ({self.label})" if self.label else f"Score: {self.score:g}")
        return out
