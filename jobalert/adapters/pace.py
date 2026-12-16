"""Asking a site more slowly once it says "too many requests" (429) (NFR3).

Many companies share one job platform (about 170 use Workday), which counts every request from
this computer together. So a refusal slows down all requests to that platform, not only the one
refused:
- each refusal: everyone waits, then requests go further apart; they speed up again as it answers
- GIVE_UP refusals in a row: it's refusing this computer, so the rest are skipped at once
- SLOW_MINUTES after the first refusal: the rest are skipped too, so a check always ends
A check tries the skipped ones again at the end (second_chance), and the next check starts with them.
"""
import threading
import time
from urllib.parse import urlsplit

PAUSE = 10               # seconds everyone waits after a refusal, unless the site asks for longer
MAX_PAUSE = 30
FIRST_GAP, MAX_GAP = 0.5, 2.0     # seconds between requests once the site has refused
SPEED_UP_AFTER = 60      # answers in a row
GIVE_UP = 8
SLOW_MINUTES = 20
SECOND_CHANCE_MINUTES = 5


class _Pace:
    def __init__(self):
        self.lock = threading.Lock()
        self.next_at = self.gap = self.slowed_at = 0.0
        self.stop_at = None              # when to stop trying (set at the first refusal)
        self.refusals = self.answers = 0

    def turn(self):
        """Wait until the next request may go. False: don't ask, the site is refusing this computer."""
        with self.lock:
            now = time.monotonic()
            if self.refusals >= GIVE_UP or (self.stop_at is not None and self.gap and now > self.stop_at):
                return False
            go = max(now, self.next_at)
            if self.gap or go > now:
                self.next_at = go + self.gap
        if go > now:
            time.sleep(go - now)
        return True

    def refused(self, asked_at, wait):
        with self.lock:
            now = time.monotonic()
            self.refusals += 1
            self.answers = 0
            if self.stop_at is None:
                self.stop_at = now + SLOW_MINUTES * 60
            if asked_at >= self.slowed_at:          # not one that was already on its way when we slowed down
                self.gap = min(max(self.gap * 2, FIRST_GAP), MAX_GAP)
                self.slowed_at = now
            self.next_at = max(self.next_at, now + min(wait or PAUSE, MAX_PAUSE))

    def answered(self):
        with self.lock:
            self.refusals = 0
            self.answers += 1
            if self.gap and self.answers >= SPEED_UP_AFTER:
                self.answers = 0
                self.gap = self.gap / 2 if self.gap > FIRST_GAP else 0.0
                if not self.gap:
                    self.stop_at = None             # back to normal

    def second_chance(self):
        with self.lock:
            self.refusals = 0
            if self.stop_at is not None:
                self.stop_at = time.monotonic() + SECOND_CHANCE_MINUTES * 60


_paces, _lock = {}, threading.Lock()


def of(url):
    """The pace of the platform an address belongs to (acme.wd5.myworkdayjobs.com -> myworkdayjobs.com)."""
    site = ".".join((urlsplit(url).hostname or "").split(".")[-2:])
    with _lock:
        return _paces.setdefault(site, _Pace())


def second_chance():
    """Before the skipped companies are tried again: ask refusing sites once more, still slowly."""
    with _lock:
        paces = list(_paces.values())
    for p in paces:
        p.second_chance()


def forget():
    with _lock:
        _paces.clear()
