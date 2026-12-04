"""Command line (until the app's interface exists).

    python -m jobalert settings --data DIR                       show settings
    python -m jobalert settings --data DIR filters.titles='["product designer"]'   change settings (JSON values)
    python -m jobalert check --data DIR [--limit N]              run one check
    python -m jobalert jobs --data DIR                           list matched jobs in the window, best first
    python -m jobalert quiet-check --data DIR [--all | --company NAME ...]   re-read careers pages (FR12)
    python -m jobalert run --data DIR [--where laptop|cloud]     a scheduled run: hand-over, check, alert, sync
    python -m jobalert sync --data DIR                           sync with the GitHub repo now
Installed app (called by the schedule, the shortcut and install.py):
    python -m jobalert tick|serve|open|register|update|uninstall|background [--base DIR]
"""
import argparse
import json

from .bootstrap import build
from .check_run import run_check


def _settings(args, services):
    store = services.store
    s = store.settings.get()
    for change in args.changes:
        path, _, value = change.partition("=")
        section, _, name = path.partition(".")
        s = s.changed(section, **{name: json.loads(value)})
    if args.changes:
        store.settings.save(s)
    print(json.dumps(s.to_dict(), indent=1))


def _check(args, services):
    def progress(done, total, company, outcome, still_running, seconds):
        if outcome == "waiting":
            names = ", ".join(still_running[:5]) + (" ..." if len(still_running) > 5 else "")
            print(f"[{seconds:5.0f}s] {done}/{total} done; still fetching {len(still_running)}: {names}", flush=True)
            return
        if done % 10 == 0 or done == total:
            print(f"[{seconds:5.0f}s] {done}/{total} companies done and saved", flush=True)
        if outcome != "ok":
            print(f"  {outcome:<8} {company}", flush=True)

    report = run_check(services.store, services.source, services.catalog, services.connectivity,
                       limit=args.limit, progress=progress, finder=services.finder)
    print(f"\nRun {report.status}: {report.checked} companies checked, {len(report.new_matches)} new matches, "
          f"{len(report.low_score)} low-score, {len(report.failed)} failed, {len(report.skipped)} skipped "
          f"(too many requests), {len(report.broken)} broken.")
    if report.first_fetch:
        print(f"{len(report.first_fetch)} companies were fetched for the first time, so all their current "
              f"matches count as new.")
    if report.quiet and report.quiet.checked:
        _print_quiet(report.quiet)
    for s in report.new_matches[:15]:
        locs = ", ".join(list(s.job.locations[:2]) + s.extra_locations[:1])
        print(f"  {s.label:<11} {s.job.title[:50]:<51} {s.job.company[:24]:<25} {locs[:30]:<31} {s.reason[:60]}")


def _print_quiet(q):
    print(f"Quiet-company check: {len(q.checked)} checked, {len(q.moved)} moved to a new board, "
          f"{len(q.needs_reader)} need a reader, {len(q.skipped)} skipped (too many requests; tried next week).")
    for name, where in q.moved.items():
        print(f"  moved     {name}: now {where}")
    for name in q.needs_reader:
        print(f"  no board  {name}")


def _quiet(args, services):
    from .quiet_check import quiet_check

    def progress(done, total, company):
        print(f"[{done}/{total}] {company}", flush=True)
    _print_quiet(quiet_check(services.store, services.catalog, services.finder, services.source, only=args.company,
                             everyone=args.all, progress=progress))


def _remote(services):
    from ..adapters.secrets import SecretStore
    from .scheduled import github_remote
    if services.store.settings.get().app.storage != "github":
        return None
    return github_remote(services, SecretStore().get_token())


def _run(args, services):
    from .scheduled import scheduled_run

    def progress(done, total, company, outcome, still_running, seconds):
        if outcome == "waiting":
            print(f"[{seconds:5.0f}s] {done}/{total} done; still fetching: {', '.join(still_running[:4])}", flush=True)
        elif done % 25 == 0 or done == total:
            print(f"[{seconds:5.0f}s] {done}/{total} done", flush=True)
    result = scheduled_run(services, where=args.where, remote=_remote(services), limit=args.limit, force=args.force,
                           progress=progress)
    if not result.ran:
        print(f"Not running: {result.reason}")
        return
    r = result.report
    print(f"Run {r.status}: {r.checked} checked, {len(r.new_matches)} new matches, {len(r.low_score)} low-score, "
          f"{len(r.failed)} failed, {len(r.skipped)} skipped.")
    print(f"Alert: {result.alert['id'] if result.alert else 'none (nothing new)'}; sync: {result.sync_status or 'local storage'}")


def _sync(args, services):
    from .sync import sync
    remote = _remote(services)
    if remote is None:
        print("Storage is on this computer only; nothing to sync.")
        return
    r = sync(remote)
    print(f"Sync {r.status}: {len(r.merged_from_remote)} files took changes from elsewhere; "
          f"{'pushed' if r.pushed else 'nothing pushed'}. {r.detail}")


def _installed(args):
    """Commands of the installed app; they work on the install folder, not on --data."""
    import sys
    from .. import __version__
    from ..adapters.secrets import SecretStore
    from ..adapters.system import Install
    from ..domain.timeutil import now_iso
    from . import local, update
    install = Install(args.base)
    if args.command == "tick":
        print(now_iso(), local.tick(install, token=SecretStore().get_token()), flush=True)
    elif args.command == "serve":
        from ..web.app import App
        from ..web.server import serve
        sock = local.activated_socket()
        serve(App(install), __version__, sock=sock, port=0 if sock else install.port)
    elif args.command == "open":
        print(local.open_app(install) or "Opened Job Alert.")
    elif args.command == "register":
        local.register(install, __version__)
        print(f"Job Alert is at http://127.0.0.1:{install.port}/")
        if args.template:
            print("Workflow files:", update.replace_workflows(install, args.template, SecretStore().get_token()) or "not needed")
    elif args.command == "background":
        from . import background
        print(now_iso(), args.kind, background.run(install, args.kind, args.names), flush=True)
    elif args.command == "update":
        print(now_iso(), update.run_update(install), flush=True)
    elif args.command == "uninstall":
        if args.delete_data and not args.yes:
            if input("Delete your jobs, statuses and notes on this computer? This can't be undone. Type yes: ") != "yes":
                sys.exit("Nothing was removed.")
        secrets = SecretStore()
        print("\n".join(["Job Alert was removed."] + local.uninstall(install, token=secrets.get_token(),
              delete_token=secrets.delete_token, delete_data=args.delete_data)))


def _jobs(args, services):
    rows = [(rec.get("score", 0), company, rec) for company, _, rec in services.store.jobs.all()
            if rec.get("matched") and not rec.get("closed")]
    for score, company, rec in sorted(rows, key=lambda r: r[0], reverse=True)[:args.top]:
        print(f"{rec.get('fit_label', ''):<11} {rec['title'][:50]:<51} {company[:24]:<25} {rec.get('fit_reason', '')[:60]}")
        if args.details:
            print("      " + "\n      ".join(rec.get("score_why", [])))


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m jobalert")
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("settings", "check", "jobs", "quiet-check", "run", "sync"):
        sp = sub.add_parser(name)
        sp.add_argument("--data", required=True, help="the person's data folder")
        if name == "settings":
            sp.add_argument("changes", nargs="*", help='section.name=JSON, e.g. filters.titles=\'["ux designer"]\'')
        if name == "check":
            sp.add_argument("--limit", type=int, help="check only the first N companies")
        if name == "jobs":
            sp.add_argument("--top", type=int, default=30)
            sp.add_argument("--details", action="store_true", help="show each job's score and how it was worked out")
        if name == "run":
            sp.add_argument("--where", choices=["laptop", "cloud"], default="laptop")
            sp.add_argument("--limit", type=int, help="check only the first N companies (testing)")
            sp.add_argument("--force", action="store_true", help="cloud: run even if it already ran today")
        if name == "quiet-check":
            sp.add_argument("--all", action="store_true", help="check every company now (the Full check button)")
            sp.add_argument("--company", nargs="*", help="check just these companies")
    for name in ("tick", "serve", "open", "register", "update", "uninstall", "background"):
        sp = sub.add_parser(name)
        sp.add_argument("--base", help="the install folder (default: the standard place)")
        if name == "background":
            sp.add_argument("kind", choices=["rescore", "quiet"])
            sp.add_argument("names", nargs="*")
        if name == "register":
            sp.add_argument("--template", help="after an update: put these workflow files in the person's repo")
        if name == "uninstall":
            sp.add_argument("--delete-data", action="store_true", help="also delete the local data folder")
            sp.add_argument("--yes", action="store_true")
    args = p.parse_args(argv)
    if hasattr(args, "base"):
        return _installed(args)
    services = build(args.data)
    {"settings": _settings, "check": _check, "jobs": _jobs, "quiet-check": _quiet, "run": _run,
     "sync": _sync}[args.command](args, services)
