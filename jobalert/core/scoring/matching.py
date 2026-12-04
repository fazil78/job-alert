"""Word matching for scoring: whole words, any case, any spacing inside a phrase."""
import re


def contains(text, word):
    """"B2B" matches "B2B," but not "B2Bx"; "design systems" matches "design\n systems"."""
    phrase = r"\s+".join(map(re.escape, word.lower().split()))
    return re.search(rf"(?<![a-z0-9]){phrase}(?![a-z0-9])", (text or "").lower()) is not None
