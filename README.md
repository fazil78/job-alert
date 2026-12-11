# Job Alert

Finds new design jobs at companies that have sponsored H-1B visas, ranks them for you, and can email you about them. It runs on your own computer (macOS or Linux).

## Set up

You need Python 3.9 or newer and Git. On a Mac, Git comes with Apple's Command Line Tools (if `git --version` offers to install them, say yes), but the Python that comes with macOS can't reach some job sites: install Python from [python.org](https://www.python.org/downloads/) or with Homebrew (`brew install python`). If `python3` still opens macOS's own, run the installer with the version you installed, for example `python3.13 install.py`.

```bash
git clone https://github.com/fazil78/job-alert.git
```

```bash
cd job-alert && python3 install.py
```

No administrator password is needed. Afterwards, open **Job Alert** with Command + Space on a Mac (type Job Alert; it's in the Applications folder inside your home folder) or app menu (Linux).

- **Update:** press **Update now** when Job Alert offers a new version. Your jobs and settings are kept.
- **Remove:** `python3 install.py --uninstall`. Your data stays unless you add `--delete-data`.
- **How jobs are ranked:** [how scoring works](docs/how-scoring-works.md).

## Contribute

Found a company it misses, or a site it reads wrong? Ask Claude (Claude Code) in this folder to fix it and send a pull request. [CLAUDE.md](CLAUDE.md) tells it how to make the change, which tests to run and how to send it. The maintainer reviews it and includes it in the next update.
