"""Merging another Store's statuses and notes into this one (the later change wins)."""
from ...core.sync import later_wins_by_key


def merge_timestamped(mine, theirs):
    return later_wins_by_key(mine, theirs)


def merge_statuses_and_notes(store, other):
    """Bring another copy's statuses and notes into `store`."""
    store.statuses.replace_all(later_wins_by_key(store.statuses.all(), other.statuses.all()))
    store.notes.replace_all(later_wins_by_key(store.notes.all(), other.notes.all()))
