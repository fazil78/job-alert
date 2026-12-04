"""ScoringConfig: everything scoring reads, with the defaults (FR7, FR2).

These are the only place the point values are set. docs/how-scoring-works.md explains
them to users; keep the two in step.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Points:
    fit: float = 3              # each "fit" word found
    common: float = 0.5         # each "common" word found
    in_title: float = 2         # extra when a fit word is also in the job title
    industry_top: float = 4     # the user's #1 industry; lower-ranked industries get a share of it
    ranked_lower: float = -4    # titles the filters marked "ranked lower" (e.g. Lead)


@dataclass(frozen=True)
class Labels:
    """What users see instead of the number (the number stays in the job's details)."""
    strong: float = 10          # "Strong fit" from this score up
    good: float = 6             # "Good fit" from this score up; "Fair fit" from low_score_threshold up


@dataclass(frozen=True)
class ScoringConfig:
    fit_words: tuple = ()       # "Words that make a job a better fit for you"
    common_words: tuple = ()    # "Words almost every job mentions, so they barely change the ranking"
    industries: tuple = ()      # the user's industries, most wanted first
    low_score_threshold: float = 3
    points: Points = Points()
    labels: Labels = Labels()
