"""Asking a site more slowly once it says "too many requests" (429) (NFR3).

Many companies share one job platform (about 170 use Workday), which counts every request from
this computer together. So a refusal slows down all requests to that platform, not only the one
refused:
- while it refuses, one request at a time asks whether it answers again, after longer and longer
  waits; the others wait for that answer, then go on where they were
- once it answers, requests stay further apart for the rest of the check (further after each refusal)
- patience() of refusing without one answer, or SLOW_MINUTES after the first refusal: the rest are
  skipped, so a check always ends
A site with one company that refuses the very first request (Microsoft, at times, for hours) is not
waited for that long: SHORT_PATIENCE.
A check tries the skipped ones again at the end (second_chance), and the next check starts with them.
"""
import threading
import time
from urllib.parse import urlsplit

PAUSE = 10               # seconds before asking again after a refusal, doubled each time (or what the site asks for)
MAX_PAUSE = 120
FIRST_GAP, MAX_GAP = 0.5, 2.0     # seconds between requests once the site has refused
PATIENCE = 10 * 60       # a full check waits this long for an answer
SHORT_PATIENCE = 45      # someone is waiting (Re-check), or it's GitHub's computer, which is often refused for good
SLOW_MINUTES = 25
SECOND_CHANCE = 5 * 60
LOOK = 0.5               # how often the waiting requests look whether it's their turn

_patience = PATIENCE


def patience(seconds):
    """How long this run waits for a refusing site."""
    global _patience
    _patience = seconds


class _Pace:
    def __init__(self):
        self.lock = threading.Lock()
        self.next_at = self.gap = self.slowed_at = 0.0
        self.refusing_since = None       # None: it answers
        self.wait = 0.0
        self.asking = False              # one request is finding out whether it answers again
        self.limit = None                # how long to wait for an answer (None: patience())
        self.stop_at = None              # when to stop trying, however it answers (set at the first refusal)
        self.given_up = False
        self.hosts = set()               # addresses asked: a platform has one for each company
        self.answers = False             # it has answered during this run

    def _limit(self):
        limit = _patience if self.limit is None else self.limit
        return limit if self.answers or len(self.hosts) > 1 else min(limit, SHORT_PATIENCE)

    def turn(self):
        """Wait until the next request may go. False: don't ask, the site is refusing this computer."""
        reserved = False
        while True:
            with self.lock:
                now = time.monotonic()
                if self.refusing_since is not None and now - self.refusing_since > self._limit() and not self.asking \
                        or self.stop_at is not None and now > self.stop_at:
                    self.given_up = True
                if self.given_up:
                    return False
                if self.refusing_since is not None:
                    reserved = False
                    if not self.asking and now >= self.next_at:
                        self.asking = True
                        return True
                    nap = LOOK if self.asking else min(LOOK, self.next_at - now)
                elif reserved or not self.gap:
                    return True
                else:
                    go = max(now, self.next_at)
                    self.next_at, reserved, nap = go + self.gap, True, go - now
            time.sleep(max(nap, 0))

    def refused(self, asked_at, wait):
        with self.lock:
            now = time.monotonic()
            if self.stop_at is None:
                self.stop_at = now + SLOW_MINUTES * 60
            if asked_at < self.slowed_at:          # already on its way when we slowed down: says nothing new
                return
            self.asking = False
            if self.refusing_since is None:
                self.refusing_since, self.wait = now, PAUSE
                self.gap = min(max(self.gap * 2, FIRST_GAP), MAX_GAP)
            else:
                self.wait *= 2
            self.slowed_at = now
            self.next_at = now + min(max(self.wait, wait), MAX_PAUSE)

    def answered(self, asked_at):
        with self.lock:
            self.answers = True
            if self.refusing_since is not None and asked_at >= self.slowed_at:
                self.refusing_since, self.asking = None, False
                self.next_at = time.monotonic() + self.gap

    def lost(self, asked_at):
        """No answer at all (the connection dropped): another request asks."""
        with self.lock:
            if self.refusing_since is not None and asked_at >= self.slowed_at:
                self.asking = False

    def second_chance(self):
        with self.lock:
            if self.stop_at is not None:
                now = time.monotonic()
                self.given_up, self.asking, self.limit = False, False, min(_patience, SECOND_CHANCE)
                self.stop_at = now + SLOW_MINUTES * 60
                if self.refusing_since is not None:
                    self.refusing_since, self.wait, self.next_at = now, PAUSE, now


_paces, _lock = {}, threading.Lock()


def of(url):
    """The pace of the platform an address belongs to (acme.wd5.myworkdayjobs.com -> myworkdayjobs.com)."""
    host = urlsplit(url).hostname or ""
    with _lock:
        p = _paces.setdefault(".".join(host.split(".")[-2:]), _Pace())
        p.hosts.add(host)
        return p


def second_chance():
    """Before the skipped companies are tried again: ask refusing sites once more, still slowly."""
    with _lock:
        paces = list(_paces.values())
    for p in paces:
        p.second_chance()


def forget():
    with _lock:
        _paces.clear()
