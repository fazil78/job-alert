"""What the screens ask for and can do: one method per request, plain dicts in and out.

server.py turns HTTP into calls on this class. Everything real happens in jobalert/app."""
import csv
import io
import json
import math
import subprocess
import sys
import threading
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests

from .. import __version__
from ..adapters.github_api import GitHubAPI
from ..adapters.readers.board_links import board_page
from ..adapters.secrets import SecretStore
from ..adapters.storage import STATUSES
from ..adapters.system import manager as schedule_manager
from ..adapters.system.lock import single_run
from ..app import background, companies, github_setup, setup_steps, switching, update
from ..app.bootstrap import build
from ..app.rescore import stored_job
from ..app.restore import restore
from ..app.scheduled import github_remote
from ..app.status import FREE_MINUTES, check_status
from ..app.sync import sync, sync_problem, sync_record
from ..core.place_text import readable_places
from ..core import filtering, health
from ..core.filtering import FilterConfig
from ..core.health import CompanyHealth
from ..core.scoring.matching import contains
from ..domain.errors import TokenRejected
from ..domain import versions
from ..domain.keys import job_key
from ..domain.posted import local_day, posted_day
from ..domain.timeutil import now_iso, parse_iso
from ..settings import Settings

HOURS = (1, 2, 4, 8)
WINDOWS = (1, 3, 7, 14, 30, 0)          # days; 0 = any time
EMAIL_DAYS = WINDOWS
LATE_DAYS = 2            # found this many days after its posted date: the Jobs page says so
SHARED_SETTINGS = ("fetch_every_hours", "window_days", "email_posted_days", "description_keep_days", "check_yourself_due_days",
                   "sponsored_any_role")
WHY_NOT = {"site refuses scripts": "This site blocks automated access.",
           "job system needs a browser": "Its job list only works inside a browser.",
           "no job list found": "Job Alert couldn't find a job list on its site.",
           "site didn't load": "Its careers site didn't load for Job Alert.",
           "no website": "No website was found for this company.",
           "left out (decided)": "Job Alert doesn't read this company's site."}


CHECK_NOW_GAP = 5            # minutes between checks, so job sites don't block the person


class Problem(Exception):
    """Something the person can fix: shown to them as it is."""


class App:
    def __init__(self, install, secrets=None, api=GitHubAPI, manager=None):
        self.install, self.secrets, self._api = install, secrets or SecretStore(), api
        self._manager = manager
        self._services = None
        self._jobs = {}            # job file -> (changed, company, its matches)
        self._github = None        # (checked at, result)
        self._lock = threading.Lock()

    # ---- parts -------------------------------------------------------------------------------
    @property
    def services(self):
        if self._services is None:
            self._services = build(self.install.data)
        return self._services

    @property
    def store(self):
        return self.services.store

    @property
    def settings(self):
        return self.store.settings.get()

    def _remote(self):
        return github_remote(self.services, self.secrets.get_token())

    def _changed(self):
        """Saved on this computer already; the schedule pushes it to GitHub."""
        self.install.pending.touch()
        return {"ok": True}

    def _exclusive(self, message="A check is running. Try again when it's done."):
        lock = single_run(self.install.base / "check.lock")
        if not lock.__enter__():
            lock.__exit__(None, None, None)
            raise Problem(message)
        return lock

    # ---- what every screen shows -------------------------------------------------------------
    def state(self):
        s = self.settings
        runs = self.store.runs.get()
        full = [r for r in runs["history"] if not r.get("only")]         # a Re-check of one company isn't "the last check"
        last = next((r for r in reversed(full) if r["where"] == "laptop" and r["status"] == "ok"), None)
        cloud = next((r for r in reversed(full) if r["where"] == "cloud" and r["status"] == "ok"), None)
        return {"version": __version__, "setup": setup_steps.state(self.install, s), "storage": s.app.storage,
                "repo": s.app.github_repo, "paused": s.app.paused, "hours": s.app.fetch_every_hours,
                "window": s.app.window_days, "last": last, "cloud": cloud,
                "try": next((r for r in reversed(full) if r["where"] == "laptop"), None), "last_laptop": runs.get("last_laptop", ""),
                "last_ok": max(runs.get("last_laptop", ""), runs.get("last_cloud", "")),
                "synced": self._synced(),
                "sync_problem": sync_problem(self.install.data) if s.app.storage == "github" else "",
                "check": background.progress(self.install, "check"),
                "rescore": background.progress(self.install, "rescore"),
                "quiet": background.progress(self.install, "quiet"),
                "broken": self._broken(), "unread": self._unread(), "due": self._due_count(),
                "update": {"available": update.available(self.install), **update.state(self.install),
                           "needed": self.store.too_new,
                           "behind": versions.behind(runs["history"], __version__, now_iso()[:10])}}

    def _synced(self):
        """The last sync after which GitHub had all of this computer's changes (not just a download)."""
        return sync_record(self.install.data).get("ok_at", "")

    def _broken(self):
        """Companies still checked that failed 3 days running (not ones moved to Check yourself)."""
        return self._in_trouble(lambda h: h.broken)

    def _unread(self):
        """Companies whose site refused this computer ("too many requests") for 3 days."""
        return self._in_trouble(lambda h: h.unread)

    def _in_trouble(self, test):
        excluded = set(self.store.companies.get()["excluded"])
        checked = {c.name for c in companies._with_changes(self.store, self.services.catalog)}
        return sorted(n for n, d in self.store.companies.states().items()
                      if n in checked and n not in excluded and test(CompanyHealth.from_dict(d)) and not d.get("defunct"))

    def check_now(self):
        """The Check now button: a check before it's due."""
        s = self.settings
        if not setup_steps.ready_to_check(self.install, s):
            raise Problem("Finish setting up Job Alert first.")
        if s.app.paused:
            raise Problem("Job Alert is paused. Resume it in Settings first.")
        if background.progress(self.install, "check").get("running"):
            raise Problem("A check is already running.")
        last = self.store.runs.get().get("last_laptop", "")
        gone = (parse_iso(now_iso()) - parse_iso(last)).total_seconds() / 60 if last else CHECK_NOW_GAP
        if 0 <= gone < CHECK_NOW_GAP:
            wait = math.ceil(CHECK_NOW_GAP - gone)
            raise Problem(f"Job Alert checked just now. Try again in {wait} minute{'s' if wait != 1 else ''}, so job sites don't block you.")
        background.ask_for_check(self.install)
        self._start_schedule()
        return {"ok": True}

    def github_status(self):
        """Asked once when the app opens: is the token about to expire?"""
        s, token = self.settings, self.secrets.get_token()
        if s.app.storage != "github" or not token:
            return {"messages": [], "expires": ""}
        if self._github and datetime.now() - self._github[0] < timedelta(hours=6):
            return self._github[1]
        try:
            c = check_status(self._api(s.app.github_repo, token))
        except (requests.RequestException, ValueError):
            return {"messages": [], "expires": "", "unknown": True}
        result = {"messages": list(c.messages), "problem": c.token_problem,
                  "expires": c.token_expires.date().isoformat() if c.token_expires else ""}
        self._github = (datetime.now(), result)
        return result

    def sync(self):
        if self.settings.app.storage != "github":
            raise Problem("Your jobs are kept on this computer only, so there is nothing to sync.")
        if background.progress(self.install, "check").get("running"):
            r = sync(self._remote())        # safe beside a check, which can take hours on a computer that sleeps:
        else:                               # jobs GitHub has already emailed shouldn't wait for it
            lock = self._exclusive("Job Alert is busy. Try again in a minute.")
            try:
                r = sync(self._remote())
            finally:
                lock.__exit__(None, None, None)
        self._services = None
        if r.status == "offline":
            raise Problem("GitHub couldn't be reached. Your changes are saved here and will sync later.")
        if r.status != "ok":
            raise Problem(f"GitHub didn't take your changes ({r.detail}). They're saved here and Job Alert will try again.")
        return {"ok": True}

    # ---- jobs --------------------------------------------------------------------------------
    def _matches(self):
        """(company, id, record) of every matched job; files are read again only when they changed."""
        with self._lock:
            seen = set()
            for f in (self.install.data / "jobs").glob("*.json"):
                seen.add(f)
                changed = f.stat().st_mtime_ns
                if f not in self._jobs or self._jobs[f][0] != changed:
                    data = json.loads(f.read_text(encoding="utf-8"))
                    self._jobs[f] = (changed, data["company"],
                                     {j: r for j, r in data["jobs"].items() if r.get("matched")},
                                     {j: r.get("url", "") for j, r in data["jobs"].items()})
            for f in set(self._jobs) - seen:
                del self._jobs[f]
            return [(c, j, r) for _, c, records, _ in self._jobs.values() for j, r in records.items()]

    def _emailed(self):
        """Jobs named in an email of the last 30 days: {job key: (company, job id, what the email said)}.
        They stay in the list whatever happens to them later; _why_not says why they'd be gone."""
        if self.settings.app.storage != "github":
            return {}
        self._matches()                          # reads the files that changed
        with self._lock:
            ids = {(c, j): url for _, c, _, urls in self._jobs.values() for j, url in urls.items()}
        by_url = {url: cj for cj, url in ids.items() if url}
        out = {}
        for a in sorted(self.store.alerts.all(), key=lambda a: a.get("at", "")):
            for t in a.get("top", []):
                company, _, jid = t.get("key", "").partition("/")         # before 0.2.10 they had no key
                if (company, jid) not in ids:     # an email says "Microsoft", the job is stored under "Microsoft Corporation"
                    company, jid = by_url.get(t.get("url"), (company, jid))
                if jid:
                    out[job_key(company, jid)] = (company, jid, {**t, "at": a.get("at", "")})
        return out

    def _listed(self, emailed=None):
        """Every job the Jobs page can show: the matched ones, and emailed ones that no longer match. A detail the
        saved job lost (the copy that decided it doesn't fit has no score) comes from the email."""
        emailed = self._emailed() if emailed is None else emailed
        out, seen = [], set()
        for c, j, r in self._matches():
            seen.add(job_key(c, j))
            out.append((c, j, r))
        for key, (c, j, t) in emailed.items():
            if key not in seen:
                out.append((c, j, {"first_seen": t["at"], "locations": [x for x in t.get("location", "").split("; ") if x],
                                   **self.store.jobs.of_company(c).get(j, {})}))
        return [(c, j, r if r.get("fit_label") or job_key(c, j) not in emailed else {
            "title": e["title"], "url": e["url"], **r, "fit_label": e.get("fit", ""), "fit_reason": e.get("why", ""), "score": e.get("score", 0)})
            for c, j, r in out for e in [emailed.get(job_key(c, j), (0, 0, {}))[2]]]

    def _why_not(self, company, jid, r, filters, excluded):
        """Why an emailed job wouldn't be in the list otherwise ("" if it would; closed has its own tag)."""
        if company in excluded:
            return "Emailed to you, but you've excluded this company"
        result = filtering.check(stored_job(self.store, company, jid, r), filters)
        if not result.keep or not r.get("matched"):
            why = result.reasons[-1] if not result.keep else r.get("left_out") or r.get("hidden_reason")
            return "Emailed to you, but doesn't fit your settings" + (f": {why}" if why else "")
        return "Emailed to you, but scores low with your settings" if r.get("low_score") else ""

    def _tags(self, r):
        out = []
        if r.get("reopened"):
            out.append({"reposted": r["reopened"]})
        if r.get("closed"):
            out.append({"closed": r["closed"]})
        if r.get("repost_hint"):
            out.append({"text": r["repost_hint"]})
        if r.get("shown_because_new_company"):
            out.append({"text": "Shown because the company was just added"})
        return out + [{"text": t} for t in r.get("tags", [])]

    def _zone(self):
        try:
            return ZoneInfo(self.settings.app.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            return timezone.utc

    def _dates(self, company, r, first_read, zone):
        """Posted and Found for one job, and what Job Alert knows about why they differ."""
        first = r.get("first_seen", "")
        found = r.get("matched_at") or first            # an old posting let in by its new title, or a new search
        fday = local_day(found, zone)
        pday, over = posted_day(r.get("posted"), fday)  # "Posted Today" was read when it matched, not when first seen
        why = []
        if first and first_read(company) == first:
            why.append({"kind": "new_company"})
        if r.get("matched_at"):
            why.append({"kind": r.get("matched_why") or "search", "at": r["matched_at"]})
        # The day it counts from in "New in the last ...": posted or found, whichever is later (some companies show
        # a job days after the date they put on it). Jobs let in all at once (a company read for the first time, a
        # changed search) go by their posted date, or they'd flood the list.
        bulk = any(x["kind"] in ("new_company", "search") for x in why) and not any(x["kind"] == "title" for x in why)
        day = (pday or local_day(first, zone)) if bulk else max(x for x in (pday, fday) if x) if pday or fday else None
        return {"found": found, "first_seen": first, "posted_day": pday.isoformat() if pday else "", "posted_over_month": over,
                "found_day": fday.isoformat() if fday else "", "age": day.isoformat() if day else "",
                "found_late": bool(pday and fday and not bulk and (fday - pday).days >= LATE_DAYS), "found_why": why}

    def _first_read(self):
        """company -> when Job Alert first read its site (its earliest stored job), remembered per call."""
        memo = {}

        def first(company):
            if company not in memo:
                memo[company] = min((x.get("first_seen", "") for x in self.store.jobs.of_company(company).values()
                                     if x.get("first_seen")), default="")
            return memo[company]
        return first

    def _row(self, company, jid, r, statuses, industries, names, first_read=None, zone=None):
        key = job_key(company, jid)
        return {**self._dates(company, r, first_read or self._first_read(), zone or self._zone()),"key": key, "title": r.get("title", ""), "company": names(company), "url": r.get("url", ""),
                "industries": list(industries(company)), "locations": readable_places(r.get("locations", [])),
                "addresses": readable_places(r.get("locations", []), whole=True),
                "seen": r.get("matched_at") or r.get("first_seen", ""), "label": r.get("fit_label", ""),
                "reason": r.get("fit_reason", ""), "score": r.get("score", 0), "low": bool(r.get("low_score")),
                "status": statuses.get(key, {}).get("status", "New"), "closed": r.get("closed", ""),
                "tags": self._tags(r)}

    def jobs(self):
        statuses = self.store.statuses.all()
        industries = companies.industries_of(self.store, self.services.catalog)
        names = companies.shown_names(self.store)
        excluded = set(self.store.companies.get()["excluded"])
        rows, first_read, zone = [], self._first_read(), self._zone()
        emailed, filters = self._emailed(), self.settings.filters
        for c, j, r in self._listed(emailed):
            x = self._row(c, j, r, statuses, industries, names, first_read, zone)
            if x["key"] in emailed:
                self._mark_emailed(x, c, j, r, filters, excluded)
            elif x["status"] == "New" and (c in excluded or r.get("closed")):
                continue
            rows.append(x)
        rows.sort(key=lambda x: (-x["score"], x["title"]))
        today = datetime.now(zone).date().isoformat()
        return {"jobs": rows, "window": self.settings.app.window_days, "windows": WINDOWS, "statuses": STATUSES,
                "today": today, "emails": self.settings.app.storage == "github"}

    def _mark_emailed(self, row, company, jid, r, filters, excluded):
        why = self._why_not(company, jid, r, filters, excluded)
        row["low"] = False                       # emails name matches only, so that's where people look for it
        if why:
            row["tags"].insert(0, {"text": why})

    def _find(self, key):
        for c, j, r in self._listed():
            if job_key(c, j) == key:
                return c, j, r
        raise Problem("That job isn't in your list any more.")

    def job(self, key):
        c, j, r = self._find(key)
        s = self.settings
        statuses = self.store.statuses.all()
        text = self.store.descriptions.get(c, j)
        row = self._row(c, j, r, statuses, companies.industries_of(self.store, self.services.catalog),
                        companies.shown_names(self.store))
        if key in self._emailed():
            self._mark_emailed(row, c, j, r, s.filters, set(self.store.companies.get()["excluded"]))
        words = [w for w in s.scoring.fit_words + s.scoring.common_words if contains(f"{r.get('title', '')}\n{text}", w)]
        return {**row, "description": text, "words": words, "why": r.get("score_why", []), "posted": r.get("posted", ""),
                "first_seen": r.get("first_seen", ""), "note": self.store.notes.get(key),
                "emails": s.app.storage == "github",
                "history": statuses.get(key, {}).get("history", []), "statuses": STATUSES}

    def set_status(self, key, status):
        if status not in STATUSES:
            raise Problem("That isn't a status.")
        self._find(key)
        self.store.statuses.set(key, status)
        return self._changed()

    def set_note(self, key, text):
        self._find(key)
        self.store.notes.set(key, str(text)[:20000])
        return self._changed()

    def set_window(self, days):
        if days not in WINDOWS:
            raise Problem("Choose one of the listed windows.")
        wider = (days or 10 ** 6) > (self.settings.app.window_days or 10 ** 6)
        self.store.settings.save(self.settings.changed("app", window_days=days))
        if wider:                        # jobs that weren't re-scored while they were out of the window
            background.start(self.install, "rescore")
        return self._changed()

    # ---- companies ---------------------------------------------------------------------------
    def companies(self):
        prefs, states = self.store.companies.get(), self.store.companies.states()
        excluded = set(prefs["excluded"])
        added = {a["name"]: a for a in prefs["added"]}
        rows_in = {r["company"]: r for r in self.services.catalog.rows()}
        names = companies.shown_names(self.store)
        merged = {m[1]: m[0] for m in prefs["merges"]}
        lists = {"active": [], "attention": [], "excluded": [], "defunct": []}
        any_role = self.settings.app.sponsored_any_role
        design = self.services.catalog.design_sponsors()
        now = now_iso()
        quiet = set(health.quiet_due({n: CompanyHealth.from_dict(states.get(n)) for n in states}, now))
        def link(c):        # careers page; else the jobs page on its board; else its website
            site = rows_in.get(c.name, {}).get("website", "")
            return c.careers_url or board_page(c.source, c.detail) or (f"https://{site}" if site else "")
        listed = [(c.name, c.source, c.industries, link(c)) for c in companies._with_changes(self.store, self.services.catalog)]
        for name, source, industries, url in listed:
            if not any_role and name not in design and name not in added and name not in excluded:
                continue
            h = CompanyHealth.from_dict(states.get(name))
            note = ""
            if name in merged:
                note = f"Shown as {names(name)}"
            elif h.broken:
                note = ("A fix will arrive in an app update." if name not in added else
                        "Its jobs page may have moved. Re-check it, or remove it and add its new address.")
            elif h.unread:
                note = "Not read for 3 days: its site says this computer sends too many requests"
            elif source == "workday":
                note = "Often blocks cloud checks: checked from this computer"
            elif name in quiet:
                note = "No new job for 14 days: included in the weekly check"
            row = {"name": name, "industries": list(industries), "board": source, "last_new": h.last_new,
                   "last_ok": h.last_ok, "note": note, "added": name in added, "url": url,
                   "merged": merged.get(name, ""), "website": rows_in.get(name, {}).get("website", ""),
                   "h1b": int(rows_in[name].get("h1b_filings_3y") or 0) if name in rows_in else ""}   # blank: one you added
            where = "excluded" if name in excluded else "defunct" if h.defunct else "attention" if h.broken else "active"
            lists[where].append(row)
        checked = companies.companies_to_check(self.store, self.services.catalog)
        return {"lists": lists, "checked": len(checked), "quiet_due": len(quiet & {c.name for c in checked}),
                "need_reader": [a["name"] for a in prefs["added"] if not a.get("source")],
                "suggestions": companies.merge_suggestions(self.store, [r for r in rows_in.values() if r["status"] == "ready"]),
                "industries": self.all_industries(), "quiet": background.progress(self.install, "quiet")}

    def all_industries(self):
        found = {t.strip() for r in self.services.catalog.rows() for t in r["industry"].split(";") if t.strip()}
        return sorted(found - {"Other"}) + ["Other"]

    def _known(self, name):
        names = {c.name for c in companies._with_changes(self.store, self.services.catalog)}
        names |= {a["name"] for a in self.store.companies.get()["added"]} | {r["company"] for r in self.services.catalog.rows()}
        if name not in names:
            raise Problem("That company isn't on your list.")

    def company_action(self, action, name="", other="", industries=(), text=""):
        if action == "add":
            added = companies.add_company(self.store, self.services.catalog, text, self.services.finder)
            self._changed()
            return {"ok": True, **added}
        self._known(name)
        if action == "exclude":
            companies.exclude(self.store, name)
        elif action == "include":
            companies.include(self.store, name)
            companies.set_defunct(self.store, name, False)
        elif action == "defunct":
            companies.set_defunct(self.store, name, True)
        elif action == "remove":
            companies.remove_added(self.store, name)
        elif action == "tags":
            allowed = set(self.all_industries())
            companies.set_tags(self.store, name, [i for i in industries if i in allowed])
            background.start(self.install, "rescore")
        elif action == "merge":
            self._known(other)
            companies.merge(self.store, name, other)
        elif action == "unmerge":
            companies.unmerge(self.store, name, other)
        elif action == "separate":
            companies.keep_separate(self.store, name, other)
        elif action == "checked":
            companies.mark_checked(self.store, name)
        elif action == "unchecked":
            self.store.companies.change(lambda d: d["checked"].pop(name, None))
        else:
            raise Problem("Job Alert doesn't know that action.")
        return self._changed()

    def recheck(self, name=""):
        """The quiet-company check: all that are due, or one company."""
        if name:
            self._known(name)
        return {"ok": True, "started": background.start(self.install, "quiet", *([name] if name else []))}

    def reader_prompt(self):
        from ..app.prompts import reader_prompt
        names = [a for a in self.store.companies.get()["added"] if not a.get("source")]
        return {"prompt": reader_prompt(names, self.settings)}

    # ---- check yourself ----------------------------------------------------------------------
    def _yourself(self):
        prefs, s = self.store.companies.get(), self.settings
        mine, excluded = set(s.scoring.industries), set(prefs["excluded"])
        checked, due_days, today = prefs["checked"], s.app.check_yourself_due_days, date.today()
        out = []

        def add(name, link, label, reason, count, industries):
            last = checked.get(name, "")
            due = not last or (today - date.fromisoformat(last)).days >= due_days
            out.append({"name": name, "link": link, "label": label, "reason": reason, "design": count,
                        "industries": industries, "checked": last, "due": due})
        for r in self.services.catalog.rows():
            if r["not_ready_category"] not in WHY_NOT or r["status"] == "ready" or r["company"] in excluded:
                continue
            industries = [t.strip() for t in r["industry"].split(";") if t.strip()]
            if mine and not mine & set(prefs["tags"].get(r["company"], industries)):
                continue
            link = r["careers_link"] or r["careers_url"]
            home = r["careers_link_check"] == "not found" or not link
            link = link or (f"https://{r['website']}" if r["website"] else "")
            add(r["company"], link, "Careers page not found; this opens the company website" if home and link else "",
                WHY_NOT[r["not_ready_category"]], int(r["design_filings_3y"] or 0), industries)
        out.sort(key=lambda x: (-x["design"], x["name"]))
        own = [a for a in prefs["added"] if not a.get("source") and a["name"] not in excluded]
        rest, out = out, []
        for a in own:
            add(a["name"], a.get("careers_url", ""), "", "You added it, and Job Alert can't read its jobs page yet.", 0, [])
        return out + rest

    def _due_count(self):
        return sum(x["due"] for x in self._yourself())

    def check_yourself(self):
        return {"companies": self._yourself(), "due_days": self.settings.app.check_yourself_due_days,
                "industries": list(self.settings.scoring.industries)}

    # ---- activity ----------------------------------------------------------------------------
    def activity(self):
        runs = self.store.runs.get()
        alerts = {a.get("at", "") for a in self.store.alerts.all() if not a.get("test")}
        rows = [{**r, "emailed": r["at"] in alerts and self.settings.app.storage == "github"}
                for r in reversed(runs["history"][-60:])]
        updates = [u for u in versions.updates_seen(runs["history"], self.install.info().get("updates", []))
                   if not rows or u["at"] >= rows[-1]["at"]]
        return {"runs": rows, "updates": updates, "hours": self.settings.app.fetch_every_hours, "paused": self.settings.app.paused,
                "last_laptop": runs.get("last_laptop", ""), "storage": self.settings.app.storage,
                "sync_failures": list(reversed(sync_record(self.install.data).get("recent", [])))}

    def minutes(self):
        s, token = self.settings, self.secrets.get_token()
        if s.app.storage != "github":
            raise Problem("GitHub's minutes are only used when your jobs are kept in GitHub.")
        if not token:
            raise Problem("No access token is saved on this computer, so GitHub can't be asked.")
        now = datetime.now(timezone.utc)
        try:
            used = self._api(s.app.github_repo, token).actions_minutes_used(now)
        except TokenRejected:
            raise Problem("GitHub didn't accept the access token. Replace it in Settings.") from None
        except requests.RequestException:
            raise Problem("GitHub couldn't be reached. Try again in a moment.") from None
        reset = (now.replace(day=1) + timedelta(days=32)).replace(day=1).date().isoformat()
        return {"used": used, "free": FREE_MINUTES, "resets": reset}

    # ---- settings ----------------------------------------------------------------------------
    def get_settings(self):
        s = self.settings
        return {"settings": s.to_dict(), "industries": self.all_industries(), "hours": HOURS, "email_days": EMAIL_DAYS,
                "has_token": bool(self.secrets.get_token()), "states": sorted(_states()),
                "default_seniority": FilterConfig().seniority}

    def save_settings(self, section, changes):
        """Change some values of one section ("filters", "scoring" or "app")."""
        allowed = {"filters": {"titles", "title_exclude", "experience_years", "seniority", "location", "sponsorship"},
                   "scoring": {"fit_words", "common_words", "industries", "low_score_threshold"},
                   "app": {"fetch_every_hours", "sponsored_any_role", "check_yourself_due_days", "timezone",
                           "description_keep_days", "email_posted_days"}}
        if section not in allowed or not isinstance(changes, dict) or set(changes) - allowed[section]:
            raise Problem("That setting can't be changed here.")
        changes = _clean(section, changes)
        before = self.settings
        try:
            after = before.changed(section, **changes)
        except (KeyError, TypeError, ValueError):
            raise Problem("That value doesn't work for this setting.") from None
        if section == "filters" and not after.filters.titles:
            raise Problem("Keep at least one job title.")
        self.store.settings.save(after)
        if setup_steps.state(self.install, after)["done"] and (after.filters, after.scoring) != (before.filters, before.scoring):
            background.start(self.install, "rescore")
        return self._changed()

    def pause(self, paused):
        self.store.settings.save(self.settings.changed("app", paused=bool(paused)))
        return self._changed()

    def export_settings(self):
        d = self.settings.to_dict()
        return {"job_alert_settings": 1, "filters": d["filters"], "scoring": d["scoring"],
                "app": {k: d["app"][k] for k in SHARED_SETTINGS}}

    def import_settings(self, data):
        if not isinstance(data, dict) or data.get("job_alert_settings") != 1:
            raise Problem("That file isn't a Job Alert settings file.")
        s = self.settings.to_dict()
        merged = {"filters": data.get("filters", s["filters"]), "scoring": data.get("scoring", s["scoring"]),
                  "app": {**s["app"], **{k: v for k, v in data.get("app", {}).items() if k in SHARED_SETTINGS}}}
        try:
            merged["filters"] = {**merged["filters"], **_clean("filters", merged["filters"])}
            merged["scoring"] = {**merged["scoring"], **_clean("scoring", merged["scoring"])}
            merged["app"] = {**merged["app"], **_clean("app", {k: merged["app"][k] for k in SHARED_SETTINGS if k != "window_days"})}
            new = Settings.from_dict(merged, lenient=True)      # a newer version's file: skip what isn't known
        except (KeyError, TypeError, ValueError, AttributeError, Problem):
            raise Problem("That settings file has values this version doesn't understand.") from None
        self.store.settings.save(new)
        background.start(self.install, "rescore")
        return self._changed()

    def export_csv(self):
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["Title", "Company", "Locations", "Fit", "Score", "Status", "Status date", "Status history", "Note",
                    "First seen", "Closed", "Link"])
        statuses, notes = self.store.statuses.all(), self.store.notes.all()
        for c, j, r in sorted(self._listed(), key=lambda m: m[2].get("first_seen", ""), reverse=True):
            key = job_key(c, j)
            st = statuses.get(key, {})
            w.writerow([_safe(x) for x in (
                r.get("title", ""), c, "; ".join(readable_places(r.get("locations", []), whole=True)), r.get("fit_label", ""), r.get("score", ""),
                st.get("status", "New"), st.get("at", "")[:10],
                "; ".join(f"{h['status']} {h['at'][:10]}" for h in st.get("history", [])),
                notes.get(key, {}).get("text", ""), r.get("first_seen", "")[:10], r.get("closed", "")[:10], r.get("url", ""))])
        return out.getvalue()

    # ---- GitHub and storage ------------------------------------------------------------------
    def check_token(self, repo, token):
        return github_setup.check_access(repo.strip(), token.strip(), self._api)

    def connect_github(self, repo, token, start_over=False):
        repo, token = repo.strip(), token.strip()
        access = github_setup.check_access(repo, token, self._api)
        if not access["ok"]:
            raise Problem(access["message"])
        in_setup = not setup_steps.state(self.install, self.settings)["done"]
        saved = self.settings.filters.titles
        lock = self._exclusive()
        try:
            r = github_setup.connect(self.install, repo, token, start_over)
        finally:
            lock.__exit__(None, None, None)
            self._services = None
        if not r["ok"]:
            raise Problem("Nothing changed. Your job list is still on this computer, exactly as it was. " + r["message"])
        self.secrets.set_token(token)
        self._github = None
        now = self.settings
        if in_setup:
            setup_steps.save(self.install, now, saved=max(setup_steps.GITHUB, setup_steps.state(self.install, now)["saved"]), storage="github")
        elif start_over and not now.filters.titles:
            setup_steps.restart(self.install)
        return {"ok": True, "expires": access["expires"], "message": r["message"],
                "loaded": bool(now.filters.titles and not saved), "needs_search": not now.filters.titles}

    def replace_token(self, token):
        access = github_setup.check_access(self.settings.app.github_repo, token.strip(), self._api)
        if not access["ok"]:
            raise Problem(access["message"])
        self.secrets.set_token(token.strip())
        self._github = None
        problem = update.replace_workflows(self.install, self.install.base / "template", token.strip())
        return {"ok": True, "expires": access["expires"], "message": "" if problem in ("", "ok") else problem}

    def switch_to_local(self, start_over=False):
        s = self.settings
        if s.app.storage != "github":
            raise Problem("Your jobs are already kept on this computer.")
        lock = self._exclusive()
        try:
            r = switching.to_local(self.install.data, f"https://github.com/{s.app.github_repo}.git",
                                   self.secrets.get_token(), start_over)
        finally:
            lock.__exit__(None, None, None)
            self._services = None
        if r.status != "ok":
            return {"ok": False, "unreachable": True}
        if start_over:
            setup_steps.restart(self.install)
        return {"ok": True, "jobs": len(self._matches())}

    def start_over(self):
        """Local storage only: an empty list; the old folder is kept as a backup."""
        if self.settings.app.storage == "github":
            raise Problem("Use Switch to this computer only to start over.")
        lock = self._exclusive()
        try:
            switching.to_local(self.install.data, "", None, start_over=True)
        finally:
            lock.__exit__(None, None, None)
            self._services = None
        setup_steps.restart(self.install)
        return {"ok": True}

    def send_test(self):
        if self.settings.app.storage != "github":
            raise Problem("Emails need GitHub storage.")
        lock = self._exclusive()
        try:
            r = github_setup.send_test(self.services, self.secrets.get_token())
        finally:
            lock.__exit__(None, None, None)
        if not r["ok"]:
            raise Problem(r["message"])
        return r

    def restore_points(self):
        if self.settings.app.storage != "github":
            return {"points": []}
        return {"points": self._remote().saved_times()}

    def restore(self, when):
        if self.settings.app.storage != "github":
            raise Problem("Earlier versions are only kept with GitHub storage.")
        if when not in self._remote().saved_times():
            raise Problem("Choose one of the listed times.")
        lock = self._exclusive()
        try:
            r = restore(self._remote(), when)
        finally:
            lock.__exit__(None, None, None)
            self._services = None
        if r.status != "ok":
            raise Problem("It couldn't be restored: GitHub couldn't be reached.")
        return {"ok": True}

    # ---- setup -------------------------------------------------------------------------------
    def setup_save(self, milestone, storage="", timezone_name="", **github):
        s = self.settings
        if milestone not in (0, 1, 2, 3, 4):
            raise Problem("That isn't a setup step.")
        if milestone == 1:
            if not s.filters.titles:
                raise Problem("Add at least one job title first.")
            try:
                ZoneInfo(timezone_name)
                s = s.changed("app", timezone=timezone_name)
                self.store.settings.save(s)
            except (ZoneInfoNotFoundError, ValueError, OSError):
                pass
        changes = {"saved": max(milestone, setup_steps.state(self.install, s)["saved"])}
        if storage in ("local", "github"):
            changes["storage"] = storage
        for name in ("user", "repo"):            # remembered, so they aren't asked again
            if isinstance(github.get(name), str):
                changes[name] = github[name].strip()[:150]
        setup_steps.save(self.install, s, **changes)
        return {"ok": True}

    def first_run(self):
        s = self.settings
        if not s.filters.titles:
            raise Problem("Set up your search first.")
        setup_steps.save(self.install, s, saved=setup_steps.FIRST_RUN)
        self._start_schedule()
        return {"ok": True}

    def _start_schedule(self):
        self.install.pending.touch()                 # in case starting it directly doesn't work
        try:
            (self._manager or schedule_manager(self.install)).start_check()
        except (OSError, subprocess.SubprocessError):
            pass

    def first_run_state(self):
        runs = self.store.runs.get()
        finished = any(r["status"] == "ok" for r in runs["history"])
        return {"check": background.progress(self.install, "check"), "found": len(self._matches()), "finished": finished,
                "last": runs["history"][-1] if runs["history"] else None, "storage": self.settings.app.storage}

    def finish_setup(self):
        setup_steps.save(self.install, self.settings, saved=setup_steps.FIRST_RUN, done=True)
        return {"ok": True}

    # ---- the app itself ----------------------------------------------------------------------
    def check_updates(self):
        """The Check for updates button: look now instead of waiting for the daily look."""
        reached = update.check_for_update(self.install, every_hours=0)
        return {"ok": reached, "available": update.available(self.install)}

    def update_now(self):
        return {"ok": True, "started": update.start(self.install)}

    def uninstall(self):
        self.install.logs.mkdir(parents=True, exist_ok=True)
        subprocess.Popen([sys.executable, "-c", "import sys,time,runpy; time.sleep(2); sys.argv=['jobalert','uninstall','--base',sys.argv[1]]; "
                          "runpy.run_module('jobalert', run_name='__main__')", str(self.install.base)],
                         cwd=self.install.base.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return {"ok": True}


def _states():
    from ..core.filtering.places import US_STATES
    return list(US_STATES)


def _safe(value):
    """Spreadsheets run cells that start like a formula; a leading quote makes them plain text."""
    text = str(value)
    return f"'{text}" if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _words(value, limit=200):
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        raise Problem("That list doesn't work for this setting.")
    out = []
    for x in value:
        x = " ".join(x.split())[:80]
        if x and x.lower() not in {y.lower() for y in out}:
            out.append(x)
    return out[:limit]


def _number(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise Problem(f"Use a number from {low} to {high}.")
    return value


def _clean(section, changes):
    """The values the screens send, checked before they're saved."""
    out = dict(changes)
    for name in ("titles", "title_exclude", "fit_words", "common_words", "industries"):
        if name in out:
            out[name] = _words(out[name])
    if "titles" in out:
        out["titles"] = [t.lower() for t in out["titles"]]
    if "title_exclude" in out:
        out["title_exclude"] = [t.lower() for t in out["title_exclude"]]
    if "experience_years" in out:
        years = out["experience_years"]
        if not isinstance(years, list) or len(years) != 2:
            raise Problem("Give a from and a to.")
        low, high = (_number(y, 0, 50) for y in years)
        if low > high:
            raise Problem("\"From\" must not be more than \"to\".")
        out["experience_years"] = [low, high]
    if "seniority" in out:
        if not isinstance(out["seniority"], dict) or not set(out["seniority"].values()) <= {"keep", "lower", "drop"}:
            raise Problem("That list doesn't work for this setting.")
        out["seniority"] = {" ".join(str(k).lower().split())[:80]: v for k, v in out["seniority"].items() if str(k).strip()}
    if "location" in out:
        loc = dict(out["location"])
        loc["arrangements"] = [a for a in loc.get("arrangements", []) if a in ("remote", "hybrid", "onsite")]
        if not loc["arrangements"]:
            raise Problem("Choose at least one way of working.")
        loc["states"] = [x for x in loc.get("states", []) if x in _states()]
        loc["cities"] = [c.lower() for c in _words(loc.get("cities", []))]
        loc["countries"] = ["US"]
        loc["unknown"] = "drop" if loc.get("unknown") == "drop" else "keep"
        out["location"] = loc
    if "sponsorship" in out:
        out["sponsorship"] = {k: bool(out["sponsorship"].get(k, True)) for k in ("hide_no_sponsor", "hide_citizens_only")}
    if "low_score_threshold" in out:
        _number(out["low_score_threshold"], 0, 100)
    if "email_posted_days" in out and out["email_posted_days"] not in EMAIL_DAYS:
        raise Problem("Choose one of the listed times.")
    if "fetch_every_hours" in out and out["fetch_every_hours"] not in HOURS:
        raise Problem("Choose one of the listed times.")
    if "sponsored_any_role" in out:
        out["sponsored_any_role"] = bool(out["sponsored_any_role"])
    for name in ("check_yourself_due_days", "description_keep_days"):
        if name in out:
            _number(out[name], 1, 3650)
    if "timezone" in out:
        try:
            ZoneInfo(out["timezone"])
        except (ZoneInfoNotFoundError, ValueError, OSError, TypeError):
            raise Problem("That time zone isn't known.") from None
    return out
