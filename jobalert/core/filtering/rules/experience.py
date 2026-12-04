"""Experience rule (FR6, FR4 Q4.1).

Stated years decide: keep the job when its range overlaps the user's range.
Only when no years are stated do the title's seniority words decide (keep / lower / drop).
"""
import re

from ..wording import has_phrase


_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
                 "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15}
_N = r"(\d{1,2}|" + "|".join(_NUMBER_WORDS) + r")"
_YEARS = re.compile(
    rf"(?:(?:at least|minimum(?: of)?|min\.?|over|more than)\s+)?{_N}\s*(?:\+|plus)?\s*"
    rf"(?:(?:-|–|—|to)\s*{_N}\s*\+?\s*)?(?:\(\d+\)\s*)?years?(?:'|’)?\s*(?:of\s+)?"
    rf"(?:[a-z/&,\-]+\s+){{0,6}}?(?:experience|exp\b|in (?:a |an )?(?:product|ux|design|similar|related))",
    re.I)


def _number(s):
    return int(s) if s.isdigit() else _NUMBER_WORDS[s.lower()]


def years_required(text):
    """(min, max) years the description asks for, or None. max is None for "N+ years".

    When several are stated ("5+ years of design, 2+ years leading teams") the largest
    minimum is used: it's the job's real bar, the smaller ones are side skills."""
    best = None
    for m in _YEARS.finditer(text or ""):
        lo = _number(m.group(1))
        hi = _number(m.group(2)) if m.group(2) else None
        if lo > 30 or (hi is not None and (hi < lo or hi > 30)):
            continue
        if best is None or lo > best[0]:
            best = (lo, hi)
    return best


def years_overlap(job_years, user_range):
    lo, hi = job_years
    ulo, uhi = user_range
    return lo <= uhi and (hi is None or hi >= ulo)


def _label(years):
    return f"{years[0]}+" if years[1] is None else f"{years[0]}–{years[1]}"


def apply(result, config):
    result.years = years_required(result.job.description)
    if result.years:
        want = config.experience_years
        if years_overlap(result.years, want):
            result.note(f"asks for {_label(result.years)} years")
        else:
            result.drop(f"asks for {_label(result.years)} years; you want {want[0]}–{want[1]}")
        return
    for word, action in config.seniority.items():
        if not has_phrase(result.job.title, word):
            continue
        if action == "drop":
            result.drop(f"no years stated and the title says \"{word}\"")
            return
        if action == "lower":
            result.rank_lower = True
            result.note(f"title says \"{word}\": ranked lower")
