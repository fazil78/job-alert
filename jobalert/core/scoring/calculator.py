"""Score one job (FR7). Plain word matching: no AI, no statistics.

Each word counts once however often it appears, so long postings don't win by repetition.
"""
from ...domain import ScoredJob
from .labels import fit_label, reason_line
from .matching import contains


def _industry_bonus(config, industries):
    """(breakdown label, points, short text for the reason line) for the company's best-ranked
    industry among the user's, or None."""
    ranked = [i.lower() for i in config.industries]
    best = min((ranked.index(t.lower()) for t in industries if t.lower() in ranked), default=None)
    if best is None:
        return None
    # the #1 industry gets the full bonus, the last-ranked a small share of it
    name = config.industries[best]
    return (f"industry \"{name}\" (your #{best + 1})",
            round(config.points.industry_top * (len(ranked) - best) / len(ranked), 2),
            f"{name} (your #{best + 1} industry)")


def score_one(filtered, config, industries=()):
    """FilteredJob -> ScoredJob. `industries` are the company's industry tags."""
    job, pts = filtered.job, config.points
    text = f"{job.title}\n{job.description}"
    breakdown, fit, common = [], [], []
    for w in config.fit_words:
        if contains(text, w):
            fit.append(w)
            breakdown.append((f"fit word \"{w}\"", pts.fit))
            if contains(job.title, w):
                breakdown.append((f"\"{w}\" is in the title", pts.in_title))
    for w in config.common_words:
        if contains(text, w):
            common.append(w)
            breakdown.append((f"common word \"{w}\"", pts.common))
    bonus = _industry_bonus(config, industries)
    if bonus:
        breakdown.append(bonus[:2])
    if filtered.rank_lower:
        breakdown.append(("title is ranked lower", pts.ranked_lower))
    breakdown = [(label, p) for label, p in breakdown if p]
    total = round(sum(p for _, p in breakdown), 2)
    return ScoredJob(job, total, total < config.low_score_threshold, breakdown, fit, common, filtered,
                     label=fit_label(total, config),
                     reason=reason_line(fit, bonus[2] if bonus else "", filtered.rank_lower))
