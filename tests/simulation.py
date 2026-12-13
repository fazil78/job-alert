"""A simulated world for Job Alert: computers, the cloud check, GitHub and job sites, on a fake clock.

Everything runs the app's real code (scheduled_run, the hand-over, sync, alerts) against a bare
git repo standing in for the person's GitHub repo. What GitHub itself does is imitated:
    - the email workflow: every alert file that reaches the repo is emailed once (notify.py
      looks for an issue with the alert's id first);
    - the cloud check: a fresh checkout at :17 past each hour from 02:00 to 13:00 UTC, which
      GitHub may start or skip; it emails every alert in the repo afterwards.
Computers act like the background agent: a tick every hour, and a sync soon after each edit.
Actors due in the same step act at the same time, in threads, so races with the repo are real.

    world = World(tmp, Plan(...)); world.run(); problems = world.problems()
"""
import random
import socket
import subprocess
import sys
import threading
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import jobalert  # noqa: E402
from jobalert.adapters.git_remote import GitRemote, PushResult  # noqa: E402
from jobalert.adapters.storage import Store, job_key  # noqa: E402
from jobalert.adapters.storage import jobs_repo  # noqa: E402
import jobalert.app.rescore  # noqa: E402,F401
from jobalert.app import alerts, check_run, handover, local, scheduled, sync as sync_module  # noqa: E402,F401
from jobalert.app.scheduled import scheduled_run  # noqa: E402
from jobalert.domain import CompanySource, Job, timeutil  # noqa: E402
from jobalert.app import check_run as _check_run  # noqa: E402

_check_run.RETRY_PAUSE = 0      # no waiting before the second try

GOOD_DESC = "4+ years of experience in B2B payments design. Remote in the US."
ZONE = "America/New_York"
STEP = timedelta(minutes=15)
ISO = "%Y-%m-%dT%H:%M:%SZ"
_local = threading.local()
rescore = sys.modules["jobalert.app.rescore"]


# ---- the clock -------------------------------------------------------------------------------------
class Clock:
    """One clock for the whole world; each computer may run a few minutes off (its own skew)."""

    def __init__(self, start):
        self.t = start

    def now_iso(self):
        return (self.t + getattr(_local, "skew", timedelta())).strftime(ISO)

    def install(self):
        """Point every module's now_iso at this clock, and socket.gethostname at the acting computer."""
        self._saved, real = [], timeutil.now_iso
        for m in list(sys.modules.values()):
            if getattr(m, "__name__", "").startswith("jobalert") and getattr(m, "now_iso", None) is real:
                self._saved.append((m, "now_iso", m.now_iso))
                m.now_iso = self.now_iso
        self._saved.append((socket, "gethostname", socket.gethostname))
        socket.gethostname = lambda: getattr(_local, "name", "sim")
        self._saved.append((sync_module, "_wait", sync_module._wait))
        sync_module._wait = lambda s: None

    def uninstall(self):
        for m, name, value in reversed(self._saved):
            setattr(m, name, value)


# ---- job sites -------------------------------------------------------------------------------------
class Market:
    """Job sites: jobs appear and close over time. Every actor sees the same sites."""

    def __init__(self, rng, companies, new_per_day):
        self.rng, self.companies, self.rate = rng, companies, new_per_day
        self.open, self.n, self.posted = {c: [] for c in companies}, 0, {}
        self.lock = threading.Lock()
        self.appeared = {}                 # job url -> when it appeared

    def step(self, now):
        with self.lock:
            if self.rng.random() < self.rate * STEP / timedelta(days=1):
                self.n += 1
                c = self.rng.choice(self.companies)
                j = Job(c, str(self.n), "Product Designer", f"https://{c.lower()}.example/{self.n}",
                        ("Austin, TX",), "", GOOD_DESC)
                self.open[c].append(j)
                self.appeared[j.url] = now
            for c in self.companies:
                if self.open[c] and self.rng.random() < 0.01:
                    self.open[c].pop(0)

    def fetch(self, company, titles, seen_urls=frozenset()):
        with self.lock:
            return list(self.open[company.name])

    def description(self, company, job):
        return GOOD_DESC


class Catalog:
    def __init__(self, names):
        self.list = [CompanySource(n, "fake", n, ("Finance & fintech",)) for n in names]

    def companies(self):
        return self.list


class Online:
    def __init__(self, flag):
        self.flag = flag

    def online(self):
        return self.flag()


# ---- GitHub ----------------------------------------------------------------------------------------
class SimRemote(GitRemote):
    """A computer's or the cloud's connection to the repo: may be offline, or have pushes refused."""

    def __init__(self, folder, url, actor):
        super().__init__(folder, url=url)
        self.actor = actor

    def fetch(self):
        return self.actor.online() and super().fetch()

    def push(self):
        if not self.actor.online():
            return PushResult("failed", "offline")
        if self.actor.world.rng_push.random() < self.actor.world.plan.push_failures:
            return PushResult("failed", "GitHub had a problem (simulated)")
        return super().push()


# ---- the plan --------------------------------------------------------------------------------------
@dataclass
class Plan:
    days: float = 3
    computers: tuple = ("mac",)
    off: dict = field(default_factory=dict)          # computer -> [(from_hour, to_hour)] hours since start
    offline: dict = field(default_factory=dict)      # computer -> [(from_hour, to_hour)]: on, but no internet
    skew_minutes: dict = field(default_factory=dict) # computer -> minutes its clock is off
    versions: dict = field(default_factory=dict)     # computer -> app version it runs
    edits_per_day: float = 6                          # statuses and notes the person saves, per computer
    same_moment_edits: float = 0                      # at this hour, every computer changes one job in the same second
    pause: dict = field(default_factory=dict)        # computer -> (pause_hour, resume_hour)
    settings_edits: list = field(default_factory=list)  # [(hour, computer, every_hours)]
    cloud_runs: float = 1.0                           # chance GitHub starts each scheduled cloud run
    push_failures: float = 0.0                        # chance a push fails (GitHub trouble)
    new_jobs_per_day: float = 8
    interval_hours: int = 2
    seed: int = 1
    start: str = "2026-12-07T12:00:00Z"               # a Monday, 7 am New York


# ---- actors ----------------------------------------------------------------------------------------
class Computer:
    def __init__(self, world, name, folder):
        self.world, self.name, self.folder = world, name, folder
        self.remote = SimRemote(folder, world.repo.as_uri(), self)
        self.remote.init()
        self.store = Store(folder)
        self.services = SimpleNamespace(store=self.store, source=world.market, catalog=world.catalog,
                                        connectivity=Online(self.online), finder=None)
        self.minute = world.rng.randrange(0, 60, 15)       # when its hourly tick falls
        self.pending = False
        self.version = world.plan.versions.get(name, jobalert.__version__)
        self.skew = timedelta(minutes=world.plan.skew_minutes.get(name, 0))

    def hours(self):
        return (self.world.clock.t - self.world.t0) / timedelta(hours=1)

    def _in(self, spans):
        return any(a <= self.hours() < b for a, b in spans)

    def on(self):
        return not self._in(self.world.plan.off.get(self.name, []))

    def online(self):
        return not self._in(self.world.plan.offline.get(self.name, []))

    def act(self):
        """One step of this computer: the person's edits, then the background agent."""
        if not self.on():
            return
        w, now = self.world, self.world.clock.t
        if w.rng_edits.random() < w.plan.edits_per_day * STEP / timedelta(days=1):
            self.edit()
        for hour, who, every in w.plan.settings_edits:
            if who == self.name and w.at_hour(hour):
                self.store.settings.save(self.store.settings.get().changed("app", fetch_every_hours=every))
                w.expect_setting(every, w.clock.now_iso(), self.name)
                self.pending = True
        if w.plan.same_moment_edits and w.at_hour(w.plan.same_moment_edits):
            key, at = job_key("Acme", "same-moment"), w.clock.now_iso()
            self.store.statuses.set(key, "Applied" if self.name == w.computers[0].name else "Dismissed", at=at)
            w.expect("status", key, self.store.statuses.get(key), at, self.name)
            self.pending = True
        pause = w.plan.pause.get(self.name)
        if pause and w.at_hour(pause[0]) or pause and w.at_hour(pause[1]):
            self.store.settings.save(self.store.settings.get().changed("app", paused=w.at_hour(pause[0])))
            self.pending = True
        if now.minute == self.minute or self.pending:
            self.tick()

    def edit(self):
        w = self.world
        matched = [k for k in w.matched_keys()] or [job_key("Acme", "x")]
        key = w.rng_edits.choice(matched)
        at = w.clock.now_iso()
        if w.rng_edits.random() < 0.5:
            value = w.rng_edits.choice(["Saved", "Applied", "Dismissed"])
            self.store.statuses.set(key, value)
            w.expect("status", key, value, at, self.name)
        else:
            value = f"note from {self.name} at {at}"
            self.store.notes.set(key, value)
            w.expect("note", key, value, at, self.name)
        self.pending = True

    def tick(self):
        """local.tick: a check if one is due, otherwise push what's waiting."""
        self.pending = False
        store = self.store
        if store.settings.get().app.storage != "github":
            return
        if local.check_due(store, self.world.clock.now_iso()):
            r = scheduled_run(self.services, where="laptop", remote=self.remote)
            self.world.log(f"{self.name}: {'checked' if r.ran else 'no check: ' + r.reason}"
                           + (f", {len(r.report.new_matches)} new" if r.ran else ""))
        else:
            r = sync_module.sync(self.remote)
            if r.status != "ok":
                self.pending = True           # the agent tries again on its next wake-up
                self.world.log(f"{self.name}: sync {r.status}")


class Cloud:
    """The cloud check workflow: a fresh checkout, `jobalert run --where cloud`, then notify --all."""

    def __init__(self, world):
        self.world, self.n = world, 0

    def online(self):
        return True

    def act(self):
        w = self.world
        t = w.clock.t
        if not (t.minute == 15 and 2 <= t.hour <= 13):       # cron "17 2-13 * * *", on our 15-minute steps
            return
        if w.rng_cloud.random() >= w.plan.cloud_runs:
            return
        self.n += 1
        folder = w.root / f"cloud-{self.n}"
        subprocess.run(["git", "clone", "-q", w.repo.as_uri(), str(folder)], check=True, capture_output=True)
        remote = SimRemote(folder, w.repo.as_uri(), self)
        remote.init()
        store = Store(folder)
        services = SimpleNamespace(store=store, source=w.market, catalog=w.catalog,
                                   connectivity=Online(lambda: True), finder=None)
        r = scheduled_run(services, where="cloud", remote=remote)
        w.log(f"cloud: {'checked' if r.ran else 'no check: ' + r.reason}"
              + (f", {len(r.report.new_matches)} new" if r.ran else ""))
        w.email_everything()


# ---- the world -------------------------------------------------------------------------------------
class World:
    def __init__(self, root, plan):
        self.root, self.plan = Path(root), plan
        self.rng = random.Random(plan.seed)
        self.rng_edits, self.rng_cloud, self.rng_push = (random.Random(plan.seed * 7 + i) for i in range(3))
        self.t0 = datetime.strptime(plan.start, ISO).replace(tzinfo=timezone.utc)
        self.clock = Clock(self.t0)
        self.repo = self.root / "repo.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.repo)], check=True)
        names = ["Acme", "Beta", "Cora", "Dyno", "Echo"]
        self.market = Market(self.rng, names, plan.new_jobs_per_day)
        self.catalog = Catalog(names)
        self.expected, self.settings_expected, self.emails, self.errors, self.events = {}, None, {}, [], []
        self.clock.install()
        try:
            self.computers = [Computer(self, n, self.root / n) for n in plan.computers]
            self.cloud = Cloud(self)
            self._first_setup()
        except Exception:
            self.clock.uninstall()
            raise

    def _first_setup(self):
        """Setup on the first computer: preferences, then the repo; the others join it."""
        first = self.computers[0]
        s = first.store.settings.get()
        s = s.changed("filters", titles=["product designer"]).changed(
            "scoring", fit_words=["B2B", "payments"], industries=["Finance & fintech"]).changed(
            "app", storage="github", github_repo="sim/sim", timezone=ZONE, email_posted_days=0,
            fetch_every_hours=self.plan.interval_hours)
        first.store.settings.save(s)
        sync_module.sync(first.remote)
        for c in self.computers[1:]:
            sync_module.sync(c.remote)

    # what the person did, to check against at the end
    def expect(self, kind, key, value, at, who):
        old = self.expected.get((kind, key))
        if old is None or at > old[1] or at == old[1]:
            self.expected[(kind, key)] = (value, at, who, old is not None and at == old[1])

    def expect_setting(self, every, at, who):
        if self.settings_expected is None or at >= self.settings_expected[1]:
            self.settings_expected = (every, at, who)

    def at_hour(self, hour):
        h = (self.clock.t - self.t0) / timedelta(hours=1)
        return hour <= h < hour + STEP / timedelta(hours=1)

    def matched_keys(self):
        keys = set()
        for c in self.computers:
            for company in c.store.jobs.companies():
                keys |= {job_key(company, j) for j, r in c.store.jobs.of_company(company).items() if r.get("matched")}
        return sorted(keys)

    def log(self, text):
        self.events.append(f"{self.clock.t:%a %H:%M} {text}")

    # GitHub's email workflow
    def email_everything(self):
        """notify.py: every alert file in the repo gets one email (an issue carrying its id)."""
        out = subprocess.run(["git", "--git-dir", str(self.repo), "ls-tree", "-r", "--name-only", "main", "alerts/"],
                             capture_output=True, text=True).stdout.split()
        for path in out:
            alert_id = Path(path).stem
            if alert_id not in self.emails:
                body = subprocess.run(["git", "--git-dir", str(self.repo), "show", f"main:{path}"],
                                      capture_output=True, text=True).stdout
                import json
                alert = json.loads(body)
                self.emails[alert_id] = {"at": self.clock.now_iso(), "jobs": [j["url"] for j in alert["top"]],
                                         "new_count": alert["new_count"], "where": alert["where"],
                                         "run_at": alert["at"]}

    # running
    def run(self):
        end = self.t0 + timedelta(days=self.plan.days)
        try:
            while self.clock.t < end:
                self.market.step(self.clock.t)
                actors = [c for c in self.computers if c.on()] + [self.cloud]
                self._together(actors)
                self.email_everything()            # pushes start the email workflow
                self.clock.t += STEP
            self.settle()
        finally:
            self.clock.uninstall()

    def _together(self, actors):
        def go(a):
            _local.name = getattr(a, "name", "cloud")
            _local.skew = getattr(a, "skew", timedelta())
            v = getattr(a, "version", jobalert.__version__)
            try:
                with as_version(v):
                    a.act()
            except Exception:
                self.errors.append(f"{self.clock.t:%a %H:%M} {_local.name}: {traceback.format_exc(limit=6)}")
        if len(actors) == 1 or self.plan.versions:      # version stamps are module-wide: one at a time
            for a in actors:
                go(a)
            return
        if False:
            go(actors[0])
            return
        threads = [threading.Thread(target=go, args=(a,)) for a in actors]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    def settle(self):
        """Afterwards every computer is on and online, and syncs a few times."""
        self.plan.off, self.plan.offline, self.plan.push_failures = {}, {}, 0.0
        for _ in range(3):
            for c in self.computers:
                _local.name, _local.skew = c.name, c.skew
                with as_version(c.version):
                    sync_module.sync(c.remote)
        self.email_everything()

    # ---- what must hold --------------------------------------------------------------------------
    def problems(self):
        out = [f"crash: {e}" for e in self.errors]
        out += self._edits_kept() + self._copies_agree() + self._emails_once() + self._no_missed_emails()
        out += self._run_spacing()
        return out

    def _copies(self):
        clone = self.root / "final"
        if not clone.exists():
            subprocess.run(["git", "clone", "-q", self.repo.as_uri(), str(clone)], check=True, capture_output=True)
        return {**{c.name: c.store for c in self.computers}, "repo": Store(clone)}

    def _edits_kept(self):
        out = []
        for where, store in self._copies().items():
            statuses, notes = store.statuses.all(), store.notes.all()
            for (kind, key), (value, at, who, tie) in self.expected.items():
                got = (statuses.get(key, {}).get("status") if kind == "status" else notes.get(key, {}).get("text"))
                if got != value and not tie:
                    out.append(f"edit lost on {where}: {kind} {key} = {value!r} ({who} at {at}); has {got!r}")
        if self.settings_expected:
            every, at, who = self.settings_expected
            for where, store in self._copies().items():
                got = store.settings.get().app.fetch_every_hours
                if got != every:
                    out.append(f"setting lost on {where}: every {every} h ({who} at {at}); has {got}")
        return out

    def _copies_agree(self):
        copies = self._copies()
        out, names = [], list(copies)
        for name in names[1:]:
            a, b = copies[names[0]], copies[name]
            for what, get in (("statuses", lambda s: s.statuses.all()), ("notes", lambda s: s.notes.all()),
                              ("settings", lambda s: s.settings.get().to_dict()),
                              ("jobs", lambda s: {c: s.jobs.of_company(c) for c in s.jobs.companies()})):
                if get(a) != get(b):
                    out.append(f"{what} differ between {names[0]} and {name}")
        return out

    def _emails_once(self):
        seen, out = {}, []
        for alert_id, e in sorted(self.emails.items()):
            for url in e["jobs"]:
                if url in seen:
                    out.append(f"job emailed twice: {url} in {seen[url]} and {alert_id}")
                seen[url] = alert_id
        return out

    def _no_missed_emails(self):
        """Every job that matched was in some email (or counted in one's "...and N more")."""
        emailed = {url for e in self.emails.values() for url in e["jobs"]}
        # an email lists 15 jobs and says "...and N more": those runs' other jobs count as told
        crowded = {e["run_at"] for e in self.emails.values() if e["new_count"] > len(e["jobs"])}
        repo = self._copies()["repo"]
        out = []
        for company in repo.jobs.companies():
            for j, r in repo.jobs.of_company(company).items():
                if r.get("matched") and r.get("url") not in emailed and r.get("first_seen") not in crowded:
                    out.append(f"matched job never emailed: {r.get('url')} (first seen {r.get('first_seen')})")
        return out

    def _run_spacing(self):
        repo = self._copies()["repo"]
        runs = [r for r in repo.runs.get()["history"] if r.get("status") == "ok"]
        out = []
        laptop = sorted(r["at"] for r in runs if r["where"] == "laptop")
        gap = timedelta(hours=self.plan.interval_hours) - timedelta(minutes=handover.SLACK_MINUTES + 1)
        for x, y in zip(laptop, laptop[1:]):
            if _t(y) - _t(x) < gap:
                out.append(f"two computer checks too close: {x} and {y}")
        cloud_days = {}
        for r in runs:
            if r["where"] == "cloud":
                day = _t(r["at"]).astimezone(_zone()).date()
                cloud_days[day] = cloud_days.get(day, 0) + 1
                before = [x for x in laptop if x < r["at"]]
                if before and _t(r["at"]) - _t(before[-1]) < timedelta(hours=scheduled.LAPTOP_WINDOW_HOURS) - timedelta(minutes=handover.SLACK_MINUTES + 1):
                    out.append(f"cloud checked at {r['at']} though a computer checked at {before[-1]}")
        out += [f"cloud checked {n} times on {d}" for d, n in cloud_days.items() if n > 1]
        return out

    def summary(self):
        repo = self._copies()["repo"]
        runs = [r for r in repo.runs.get()["history"] if r.get("status") == "ok"]
        return {"computer checks": sum(r["where"] == "laptop" for r in runs),
                "cloud checks": sum(r["where"] == "cloud" for r in runs),
                "emails": len(self.emails), "jobs appeared": self.market.n,
                "edits": len(self.expected)}


def _t(s):
    return datetime.strptime(s[:19] + "Z", ISO).replace(tzinfo=timezone.utc)


def _zone():
    from zoneinfo import ZoneInfo
    return ZoneInfo(ZONE)


class as_version:
    """Run as another app version (the version stamp on worked-out job details)."""

    def __init__(self, version):
        self.version = version

    def __enter__(self):
        self.saved = jobs_repo.THIS, rescore.THIS
        if self.version != jobalert.__version__:
            jobs_repo.THIS = rescore.THIS = self.version

    def __exit__(self, *exc):
        jobs_repo.THIS, rescore.THIS = self.saved
