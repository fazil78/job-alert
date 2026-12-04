"""Title rule (FR4): the title must be one of the user's titles and have no excluded word."""
from ..wording import has_phrase, has_word_start


def title_match(title, config):
    """(matched title phrase or None, excluded word or None)."""
    hit = next((p for p in config.titles if has_phrase(title, p)), None)
    bad = next((w for w in config.title_exclude if has_word_start(title, w)), None)
    return hit, bad


def apply(result, config):
    hit, bad = title_match(result.job.title, config)
    if not hit:
        result.drop("title isn't one of your titles")
        return
    result.note(f"title matches \"{hit}\"")
    if bad:
        result.drop(f"title has \"{bad}\"")
