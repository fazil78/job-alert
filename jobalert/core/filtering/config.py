"""FilterConfig: everything the filters read, with the defaults (FR4, FR5, FR6, FR11)."""
from dataclasses import dataclass, field


def _default_seniority():
    # used only when a job states no years (FR4 Q4.1): "keep" | "lower" | "drop"
    return {"lead": "lower", "staff": "drop", "principal": "drop", "manager": "drop", "director": "drop",
            "head of": "drop", "vp": "drop", "new grad": "drop", "entry level": "drop", "early career": "drop",
            "junior": "lower"}


@dataclass(frozen=True)
class LocationConfig:
    countries: tuple = ("US",)
    states: tuple = ()                                  # narrow on-site/hybrid jobs to these states
    cities: tuple = ()                                  # ...or these cities
    arrangements: tuple = ("remote", "hybrid", "onsite")
    unknown: str = "keep"                               # locations that can't be placed (Q5.1): "keep" | "drop"


@dataclass(frozen=True)
class SponsorshipConfig:
    hide_no_sponsor: bool = True       # drop jobs that say they can't sponsor a visa (else tag them)
    hide_citizens_only: bool = True    # drop jobs needing US citizenship or a clearance (else tag them)


@dataclass(frozen=True)
class FilterConfig:
    titles: tuple = ()                 # e.g. ("product designer", "ux designer")
    title_exclude: tuple = ()          # words that rule a title out; longer forms count ("intern" -> "Internship")
    experience_years: tuple = (3, 7)
    seniority: dict = field(default_factory=_default_seniority)
    location: LocationConfig = LocationConfig()
    sponsorship: SponsorshipConfig = SponsorshipConfig()
