"""
Custom readers for single large employers whose career sites aren't on a shared platform.

In data/shared_list.csv these companies have source "custom reader" and the employer's
name as the detail (e.g. "amazon"). Each module registers "employer:<name>"; the
"custom reader" reader below dispatches to it.

Not done: Meta (left out for v1: its site refuses scripted requests).
"""
from . import amazon, apple, google, microsoft, netflix, tiktok  # importing registers the readers
from ..registry import get_reader, reader

__all__ = ["amazon", "apple", "google", "microsoft", "netflix", "tiktok"]


@reader("custom reader")
def read(name, query, company=""):
    return get_reader(f"employer:{name}")(None, query, company)
