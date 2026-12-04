"""Rank a list of filtered jobs."""
from .calculator import score_one


def rank(filtered_jobs, config, industries_of=lambda company: ()):
    """Score every kept job and return them highest score first.

    filtered_jobs   list[FilteredJob]; dropped ones are ignored
    config          ScoringConfig
    industries_of   company name -> its industry tags (from the shared company list)
    Returns list[ScoredJob]; jobs below the low-score line have .low set."""
    scored = [score_one(f, config, tuple(industries_of(f.job.company) or ())) for f in filtered_jobs if f.keep]
    return sorted(scored, key=lambda s: s.score, reverse=True)
