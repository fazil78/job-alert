"""
Scoring (FR7, FR2): rank kept jobs by how well they fit, with the breakdown behind each score.

Interface:
    rank(filtered_jobs: list[FilteredJob], config: ScoringConfig, industries_of) -> list[ScoredJob]
    ScoringConfig, Points, Labels      typed settings with their defaults (config.py)
Each ScoredJob has a label ("Strong fit" ...) and a reason line for the lists and email;
the number and full breakdown (explain()) are for the job's details (labels.py).

Pure: no I/O. User-facing explanation: docs/how-scoring-works.md.
Inside: calculator.py (one job), ranking.py (a list), matching.py (finding a word).
"""
from .calculator import score_one
from .config import Labels, Points, ScoringConfig
from .labels import FAIR, GOOD, LOW, STRONG, fit_label
from .ranking import rank

__all__ = ["rank", "score_one", "ScoringConfig", "Points", "Labels", "fit_label", "STRONG", "GOOD", "FAIR", "LOW"]
