"""Every emailed job is in the app, whatever the person chose in setup.

Settings are entered the way the setup screens do it (App.save_settings, setup_save, first_run), not
left at their defaults. Then real checks run against made-up job sites, and what the emails list is
compared with what the Jobs page shows.

An email can be right by what was known then and the Mac still judge the job differently: the settings
changed since, or only one of the two could read its page. The job then stays, with the reason under it.
"""
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobalert.adapters.git_remote import GitRemote  # noqa: E402
from jobalert.adapters.readers.text import plain  # noqa: E402
from jobalert.adapters.storage import job_key  # noqa: E402
from jobalert.adapters.system import Install  # noqa: E402
from jobalert.app import background, check_run as check_run_module, run_check  # noqa: E402
from jobalert.app.alerts import record_alert  # noqa: E402
from jobalert.app.sync import sync  # noqa: E402
from jobalert.domain import CompanySource, Job  # noqa: E402
from jobalert.web.app import App  # noqa: E402

DAYS = [f"2026-12-{d:02}T10:00:00Z" for d in range(1, 29)]
TITLES = ["Product Designer", "Senior Product Designer", "Product Designer III", "Lead Product Designer", "Staff Product Designer",
          "Junior Product Designer", "Principal UX Designer", "UX Designer", "UX Designer (Contract)", "Product Design Manager",
          "Senior UX Designer: 26-03769", "Experience Designer, Payments", "Product Designer - Remote", "Associate Product Designer"]
PLACES = [("Mountain View, CA, US",), ("New York, NY",), ("Remote",), ("Remote, US",), ("London, UK",), (), ("Austin, TX", "Toronto, Canada"),
          ("San Francisco, CA (Hybrid)",), ("US - Atlanta, GA, United States of America",), ("Bengaluru, India",)]
TEXTS = ["", "Design systems and user research for B2B payments.", "5+ years of experience in product design. Design systems.",
         "1-3 years of experience. Wireframes and prototypes.", "10+ years of design experience leading teams.",
         "<p>You have <b>5+&nbsp;years</b> of product design experience.</p><ul><li>Figma</li><li>User research</li></ul>",
         "We are unable to sponsor visas. 3+ years of experience.", "Must be a US citizen. 4+ years of experience.",
         "W2 contract, 12 months. " + "Prototypes, design systems, user research. " * 20,
         "Minimum of three (3) years' experience in UX design. Hybrid, 3 days a week."]


class Site:
    """Made-up job sites. flaky: the share of job pages that can't be read (the list still can).
    Descriptions are cleaned as the app's real readers do (ReaderJobSource)."""

    def __init__(self, jobs, flaky=0.0, rng=None, during=None):
        self.jobs, self.flaky, self.rng, self.during = jobs, flaky, rng or random.Random(1), during

    def fetch(self, company, titles, seen_urls=frozenset()):
        if self.during:
            run, self.during = self.during, None
            run()
        # some readers give a shorter name than the company list's ("Microsoft"), and so do the emails
        return [Job(company.name.split()[0] if company.source == "ms" else company.name, j.job_id, j.title, j.url, j.locations if company.source != "nolist" else (), j.posted, "")
                for j in self.jobs.get(company.name, [])]

    def _page(self, job):
        if self.rng.random() < self.flaky:
            raise OSError("the connection dropped")
        return next(j for c, jobs in self.jobs.items() if c.startswith(job.company) for j in jobs if j.job_id == job.job_id)

    def description(self, company, job): return plain(self._page(job).description)            # noqa: E704

    def about(self, company, job):
        j = self._page(job)
        return {"locations": list(j.locations), "posted": j.posted}


class Catalog:
    list = [CompanySource("Akraya Inc", "sitemap", "a", ("Software & internet",)), CompanySource("Microsoft Corporation", "ms", "m", ("Software & internet",)),
            CompanySource("Robinhood Markets, Inc.", "nolist", "r", ("Finance & fintech",)), CompanySource("Acme", "x", "x", ())]

    def companies(self): return self.list                  # noqa: E704
    def rows(self): return []                              # noqa: E704
    def design_sponsors(self): return {c.name for c in self.list}       # noqa: E704


class Online:
    def online(self): return True                          # noqa: E704


def some_jobs(rng, start, n=40):
    out = {}
    for i in range(start, start + n):
        c = rng.choice(Catalog.list).name
        out.setdefault(c, []).append(Job(c, str(i), rng.choice(TITLES), f"https://x.example/{i}", rng.choice(PLACES),
                                         rng.choice(["2026-12-01", "Posted Today", "", "2026-11-28"]), rng.choice(TEXTS)))
    return out


def some_settings(rng):
    """What someone might choose on the setup screens: (section, changes) pairs, as the screens send them."""
    low = rng.randint(0, 8)
    return [("filters", {"titles": rng.sample(["Product Designer", "UX Designer", "experience designer", "designer"], rng.randint(1, 3)),
                         "title_exclude": rng.sample(["contract", "intern", "Senior", "associate"], rng.randint(0, 2)),
                         "experience_years": [low, low + rng.randint(0, 5)],
                         "seniority": {w: rng.choice(["keep", "lower", "drop"]) for w in ("senior", "lead", "staff", "principal", "junior", "manager")},
                         "location": {"states": rng.sample(["CA", "NY", "TX", "GA"], rng.randint(0, 2)), "cities": [],
                                      "arrangements": rng.sample(["remote", "hybrid", "onsite"], rng.randint(1, 3)),
                                      "unknown": rng.choice(["keep", "drop"])}}),
            ("app", {"sponsored_any_role": rng.random() < .5}),
            ("filters", {"sponsorship": {"hide_no_sponsor": rng.random() < .5, "hide_citizens_only": rng.random() < .5}}),
            ("scoring", {"fit_words": rng.sample(["design systems", "B2B", "payments", "user research", "Figma"], rng.randint(0, 4)),
                         "common_words": rng.sample(["wireframes", "prototypes"], rng.randint(0, 2)),
                         "industries": rng.sample(["Software & internet", "Finance & fintech"], rng.randint(0, 2)),
                         "low_score_threshold": rng.choice([0, 1, 3, 5])}),
            ("app", {"fetch_every_hours": 2})]


class ChangedSettings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(self.tmp.cleanup)
        self.computers = 0
        for p in (mock.patch.object(background, "start", side_effect=self.background), mock.patch.object(check_run_module, "RETRY_PAUSE", 0)):
            p.start()
            self.addCleanup(p.stop)
        self.asked = []

    def background(self, install, kind, names=()):
        self.asked.append((install, kind))       # it waits for a running check, then runs
        return True

    def run_background(self):
        while self.asked:
            install, kind = self.asked.pop(0)
            with mock.patch("jobalert.app.background.build", lambda data: self.app_of(install).services):
                background.run(install, kind, wait=0)

    def app_of(self, install):
        app = App(install, mock.Mock(), mock.Mock(), mock.Mock())
        app.services.catalog = Catalog()
        return app

    def computer(self, settings=(), finish=True):
        """A new install, taken through setup."""
        self.computers += 1
        home = Path(self.tmp.name) / f"c{self.computers}"
        install = Install(home / "base", home=home)
        install.make_folders()
        app = self.app_of(install)
        if settings:
            self.choose(app, settings)
            app.setup_save(1, timezone_name="America/New_York")
            app.setup_save(2, storage="github")
            app.store.settings.save(app.settings.changed("app", storage="github", email_posted_days=0))
            app.first_run()
            if finish:
                app.finish_setup()
        return app

    def choose(self, app, settings):
        for section, changes in settings:
            app.save_settings(section, changes)

    def check(self, app, site, at, where="laptop"):
        store = app.store
        report = run_check(store, site, Catalog(), Online(), where=where, now=at)
        self.assertEqual((report.status, report.failed), ("ok", {}))
        return record_alert(store, report) or {}

    def missing(self, app, alerts):
        """Jobs an email named that the Jobs page doesn't show under Matches, or shows without saying why it wouldn't."""
        rows = app.jobs()["jobs"]
        shown = {j["key"]: j for j in rows}
        self.assertEqual(len({j["url"] for j in rows}), len(rows), "a job is listed twice")
        out = []
        for t in (t for a in alerts for t in a.get("top", [])):
            company, jid = t["key"].split("/", 1)
            company = next(c.name for c in Catalog.list if c.name.startswith(company))
            j, r = shown.get(job_key(company, jid)), app.store.jobs.of_company(company).get(jid, {})
            if j is None or j["low"] or not j["label"] or j["title"] != t["title"]:
                out.append((t["key"], t["title"], "not shown"))
            elif not r.get("matched") and not any(x.get("text", "").startswith("Emailed to you, but doesn't fit your settings: ") for x in j["tags"]):
                out.append((t["key"], t["title"], "no reason shown", j["tags"]))
        return out


class OneComputerTest(ChangedSettings):
    def test_any_settings_chosen_in_setup(self):
        emailed = 0
        for seed in range(100):
            rng = random.Random(seed)
            app = self.computer(some_settings(rng))
            jobs, alerts = some_jobs(rng, 0), []
            for n in range(3):
                alerts.append(self.check(app, Site(jobs), DAYS[n]))
                self.assertEqual(self.missing(app, alerts), [], f"seed {seed}, check {n + 1}")
                for c, more in some_jobs(rng, 100 * (n + 1), 10).items():
                    jobs.setdefault(c, []).extend(more)
            emailed += sum(len(a.get("jobs", []) + a.get("low_jobs", [])) for a in alerts)
        self.assertGreater(emailed, 500)

    def test_job_pages_that_fail_at_first(self):
        for seed in range(50):
            rng = random.Random(seed)
            app, alerts = self.computer(some_settings(rng)), []
            jobs = some_jobs(rng, 0)
            for n in range(4):
                alerts.append(self.check(app, Site(jobs, flaky=.5 if n < 2 else 0, rng=rng), DAYS[n]))
                self.assertEqual(self.missing(app, alerts), [], f"seed {seed}, check {n + 1}")

    def test_settings_changed_while_the_check_runs(self):
        """In setup, or later: a check can take hours on a computer that sleeps."""
        for seed in range(50):
            rng = random.Random(seed)
            app, new = self.computer(some_settings(rng), finish=seed % 2 == 0), some_settings(rng)
            alerts = [self.check(app, Site(some_jobs(rng, 0), during=lambda: self.choose(app, new)), DAYS[0])]
            if seed % 2:
                app.finish_setup()
            self.assertEqual(self.missing(app, alerts), [], f"seed {seed}, right after the check")
            self.run_background()
            self.assertEqual(self.missing(app, alerts), [], f"seed {seed}, after re-sorting")


class WithGitHubTest(ChangedSettings):
    """The computer and GitHub's own check, through one repo."""

    def setUp(self):
        super().setUp()
        self.n = 0

    def pair(self, settings):
        self.n += 1
        repo = Path(self.tmp.name) / f"repo{self.n}.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(repo)], check=True)
        laptop, cloud = self.computer(settings), self.computer()
        remotes = []
        for app in (laptop, cloud):
            remotes.append(GitRemote(app.install.data, url=repo.as_uri()))
            remotes[-1].init()
            self.assertEqual(sync(remotes[-1]).status, "ok")
        return laptop, cloud, *remotes

    def test_a_setting_changed_while_offline(self):
        """GitHub still has the old settings when its check emails; then the computer syncs."""
        for seed in range(12):
            rng = random.Random(seed)
            laptop, cloud, rl, rc = self.pair(some_settings(rng))
            jobs = some_jobs(rng, 0)
            self.choose(laptop, some_settings(rng))                        # saved here, not synced
            alerts = [self.check(cloud, Site(jobs), DAYS[0], "cloud")]
            sync(rc)
            sync(rl)
            self.assertEqual(self.missing(laptop, alerts), [], f"seed {seed}, after syncing")
            self.run_background()
            alerts.append(self.check(laptop, Site(jobs), DAYS[1]))
            self.assertEqual(self.missing(laptop, alerts), [], f"seed {seed}, after the next check")

    def test_job_pages_only_one_of_them_could_read(self):
        for seed in range(12):
            rng = random.Random(seed)
            laptop, cloud, rl, rc = self.pair(some_settings(rng))
            jobs = some_jobs(rng, 0)
            alerts = [self.check(cloud, Site(jobs, flaky=.5, rng=rng), DAYS[0], "cloud")]
            mine = self.check(laptop, Site(jobs, flaky=.3, rng=rng), DAYS[1])   # both found them before either synced
            sync(rc)
            sync(rl)
            self.assertEqual(self.missing(laptop, [*alerts, mine]), [], f"seed {seed}, after syncing")

    # ---- the jobs from the report of 16 Dec 2026, with the details that matter to the filters
    REPORTED = {"Akraya Inc": [
        Job("Akraya Inc", "14470863", "Product Designer III: 26-03768", "https://x.example/a3", ("Mountain View, CA, US",), "2026-12-01", "W2 contract. Design systems."),
        Job("Akraya Inc", "14470864", "Senior Product Designer: 26-03769", "https://x.example/as", ("Mountain View, CA, US",), "2026-12-01", "W2 contract. Design systems.")],
        "Microsoft Corporation": [Job("Microsoft Corporation", "1970393557138986", "Senior Product Designer", "https://x.example/m", ("Redmond, WA, US",),
                                      "2026-12-01", "5+ years of experience in product design. Design systems.")]}
    BEGINNER = [("filters", {"titles": ["Product Designer"], "title_exclude": ["senior"], "experience_years": [1, 4]})]

    def reported(self, at_setup, later=(), flaky=0.0):
        """GitHub's check finds the jobs first. Returns (titles it emailed, {title on the Mac's Jobs page: the line under it})."""
        laptop, cloud, rl, rc = self.pair([("filters", {"titles": ["Product Designer"]}), ("scoring", {"fit_words": ["design systems"]}), *at_setup])
        self.choose(laptop, later)
        self.asked.clear()
        alert = self.check(cloud, Site(self.REPORTED, flaky), DAYS[0], "cloud")
        self.check(laptop, Site(self.REPORTED), DAYS[1])
        sync(rc)
        sync(rl)
        tags = {j["title"]: next((t["text"] for t in j["tags"] if "Emailed" in t.get("text", "")), "") for j in laptop.jobs()["jobs"]}
        return sorted(t["title"] for t in alert.get("top", [])), tags

    THREE, SENIOR, MS = "Product Designer III: 26-03768", "Senior Product Designer: 26-03769", "Senior Product Designer"

    def test_reported_jobs_with_settings_chosen_in_setup(self):
        self.assertEqual(self.reported([]), ([self.THREE, self.MS, self.SENIOR], {self.THREE: "", self.SENIOR: "", self.MS: ""}))
        self.assertEqual(self.reported(self.BEGINNER), ([self.THREE], {self.THREE: ""}))       # the other two are not emailed either

    def test_reported_jobs_settings_changed_after_setup_and_not_on_github_yet(self):
        """Exactly what was reported: until 0.2.25 only the first was in the app."""
        why = "Emailed to you, but doesn't fit your settings: title has \"senior\""
        self.assertEqual(self.reported([], later=self.BEGINNER),
                         ([self.THREE, self.MS, self.SENIOR], {self.THREE: "", self.SENIOR: why, self.MS: why}))

    def test_reported_jobs_github_could_not_read_the_pages(self):
        emailed, shown = self.reported([("filters", {"experience_years": [1, 4]}), ("scoring", {"low_score_threshold": 0})], flaky=1.0)
        self.assertIn(self.MS, emailed)                          # GitHub couldn't see that it asks for 5+ years
        self.assertEqual(shown[self.MS], "Emailed to you, but doesn't fit your settings: asks for 5+ years; you want 1–4")

    def test_emailed_jobs_that_closed_or_whose_company_was_excluded(self):
        app = self.computer([("filters", {"titles": ["Product Designer"]}), ("scoring", {"fit_words": ["design systems"]})])
        alert = self.check(app, Site(self.REPORTED), DAYS[0])
        for day in DAYS[1:3]:
            self.check(app, Site({"Microsoft Corporation": self.REPORTED["Microsoft Corporation"]}), day)     # Akraya's are gone
        app.store.companies.change(lambda d: d["excluded"].append("Microsoft Corporation"))
        self.assertEqual(self.missing(app, [alert]), [])
        jobs = {j["title"]: j for j in app.jobs()["jobs"]}
        self.assertTrue(jobs[self.SENIOR]["closed"])
        self.assertEqual(jobs[self.MS]["tags"][0]["text"], "Emailed to you, but you've excluded this company")

    def test_a_status_set_on_a_job_that_no_longer_fits_lasts_longer_than_the_email(self):
        app = self.computer([("filters", {"titles": ["Product Designer"]}), ("scoring", {"fit_words": ["design systems"]})])
        self.check(app, Site(self.REPORTED), DAYS[0])
        self.choose(app, self.BEGINNER)
        self.run_background()
        key = next(j["key"] for j in app.jobs()["jobs"] if j["title"] == self.MS)
        self.assertIn("5+ years", app.job(key)["description"])
        app.set_status(key, "Saved")
        for a in app.store.alerts.all():
            (app.install.data / "alerts" / f"{a['id']}.json").unlink()
        self.check(app, Site(self.REPORTED), DAYS[1])
        self.assertEqual([j["status"] for j in app.jobs()["jobs"] if j["key"] == key], ["Saved"])


if __name__ == "__main__":
    unittest.main()
