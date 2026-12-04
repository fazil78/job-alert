"""Turning a score into what the user sees: a fit label and one plain reason line.

The number and the full breakdown stay available in the job's details (ScoredJob.explain()).
"""
STRONG, GOOD, FAIR, LOW = "Strong fit", "Good fit", "Fair fit", "Low score"


def fit_label(score, config):
    if score >= config.labels.strong:
        return STRONG
    if score >= config.labels.good:
        return GOOD
    if score >= config.low_score_threshold:
        return FAIR
    return LOW


def reason_line(fit_found, industry, rank_lower):
    """e.g. "Matches payments, design systems · Finance & fintech (your #1 industry)"."""
    parts = []
    if fit_found:
        shown = fit_found[:4]
        more = f" and {len(fit_found) - len(shown)} more" if len(fit_found) > len(shown) else ""
        parts.append("Matches " + ", ".join(shown) + more)
    else:
        parts.append("None of your fit words")
    if industry:
        parts.append(industry)
    if rank_lower:
        parts.append("title ranked lower")
    return " · ".join(parts)
