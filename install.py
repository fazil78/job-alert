#!/usr/bin/env python3
"""
Set up Job Alert on this computer (macOS or Linux). Run it from the folder you cloned:

    python3 install.py              install, or update to the version in this folder
    python3 install.py --check      only say whether this computer has what it needs
    python3 install.py --uninstall  remove it (your data stays; add --delete-data to delete it too)

Uses only Python's standard library. Everything goes in one folder in your account; no
administrator password is needed. Running it again updates the app and keeps all data.
"""
# Written so that Python 2 can read it too, to say which Python to use (no f-strings here).
import sys

if sys.version_info < (3, 9):
    sys.exit("Job Alert needs Python 3.9 or newer; this is Python %s. Run it with python3:\n\n"
             "    python3 install.py\n" % sys.version.split()[0])

import argparse  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
from pathlib import Path  # noqa: E402

HERE = Path(__file__).resolve().parent


def problems():
    out = []
    if not sys.platform.startswith(("darwin", "linux")):
        out.append("Job Alert runs on macOS and Linux.")
    import ssl
    if ssl.OPENSSL_VERSION.startswith("LibreSSL"):
        # macOS's own python3 (/usr/bin/python3): its old LibreSSL can't connect to some job sites
        out.append("This is the Python that comes with macOS (" + sys.executable + "), which can't connect to "
                   "some companies' job sites. Install Python from https://www.python.org/downloads/ or with "
                   "Homebrew (brew install python), then run the installer with it, for example:  "
                   "python3.13 install.py")
    git = shutil.which("git")
    if not git or subprocess.run([git, "--version"], capture_output=True).returncode:
        out.append("It needs Git. On a Mac, run:  xcode-select --install")
    return out


def step(message):
    sys.stdout.write("- " + str(message) + "\n")
    sys.stdout.flush()


def install(base):
    venv = base / "venv"
    base.mkdir(parents=True, exist_ok=True)
    step("Setting up in " + str(base))
    if not (venv / "bin" / "python").exists():
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    python = str(venv / "bin" / "python")
    step("Installing the app (about a minute)")
    subprocess.run([python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--upgrade", "pip"],
                   capture_output=True)                # older pips (macOS's Python 3.9) warn about the build
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:         # build from a copy: leaves the clone clean
        shutil.copytree(HERE / "jobalert", Path(tmp) / "jobalert", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(HERE / "pyproject.toml", tmp)
        subprocess.run([python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--upgrade",
                        "--force-reinstall", "--no-deps", tmp], check=True)
        subprocess.run([python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", tmp + "[keychain]"], check=True)
    shutil.rmtree(base / "template", ignore_errors=True)
    shutil.copytree(HERE / "template", base / "template", ignore=shutil.ignore_patterns("__pycache__"))
    step("Preparing it to start quickly")
    subprocess.run([python, "-m", "compileall", "-q", str(venv / "lib")], capture_output=True)
    subprocess.run([python, "-c", "import jobalert.app.local, jobalert.web.server"], check=True, cwd=str(base))
    return python


def main():
    p = argparse.ArgumentParser(description="Set up Job Alert on this computer.")
    p.add_argument("--check", action="store_true")
    p.add_argument("--uninstall", action="store_true")
    p.add_argument("--delete-data", action="store_true")
    p.add_argument("--update", action="store_true", help=argparse.SUPPRESS)        # run by the app's Update button
    p.add_argument("--base", help=argparse.SUPPRESS)
    p.add_argument("--no-register", action="store_true", help=argparse.SUPPRESS)   # for testing
    args = p.parse_args()
    missing = problems()
    if missing:
        sys.exit("Job Alert can't be set up yet:\n" + "\n".join("- " + m for m in missing))
    if args.check:
        print("This computer has what Job Alert needs.")
        return
    default = Path.home() / ("Library/Application Support/JobAlert" if sys.platform == "darwin" else ".local/share/job-alert")
    base = Path(args.base) if args.base else default
    if args.uninstall:
        python = base / "venv" / "bin" / "python"
        if not python.exists():
            sys.exit("Job Alert isn't installed here.")
        sys.exit(subprocess.run([str(python), "-m", "jobalert", "uninstall", "--base", str(base)]
                                + (["--delete-data"] if args.delete_data else [])).returncode)
    first_time = not (base / "install.json").exists()
    python = install(base)
    if args.no_register:
        step("Installed (not registered)")
        return
    step("Adding the schedule and the Job Alert shortcut")
    subprocess.run([python, "-m", "jobalert", "register", "--base", str(base)]
                   + (["--template", str(HERE / "template")] if args.update else []), check=True, cwd=str(base))
    if args.update:
        return
    if not first_time:
        step("Updated. Your browser wasn't opened; open Job Alert as usual")
        return
    step("Done. To open Job Alert later: press Command + Space and type Job Alert" if sys.platform == "darwin" else "Done. Open Job Alert from your app menu")
    subprocess.run([python, "-m", "jobalert", "open", "--base", str(base)])


if __name__ == "__main__":
    main()
