"""GitRemote: the data folder as a git working copy of the user's repo (FR9 GitHub storage).

Runs the git command line. The GitHub token is never written to disk or into the remote
URL: it's passed to each git command as an HTTP header through environment variables.
"""
import base64
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

BRANCH = "main"
AUTHOR = ("Job Alert", "job-alert@localhost.invalid")   # .invalid: can never belong to a real account


class GitError(Exception):
    pass


@dataclass
class PushResult:
    status: str        # "ok" | "rejected" (someone else pushed first) | "failed" (unreachable / refused)
    detail: str = ""


class GitRemote:
    def __init__(self, folder, url=None, token=None):
        self.folder = Path(folder)
        self.url = url
        self._token = token

    # ---- plumbing ------------------------------------------------------------------------
    def _env(self):
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0",
               "GIT_AUTHOR_NAME": AUTHOR[0], "GIT_AUTHOR_EMAIL": AUTHOR[1],
               "GIT_COMMITTER_NAME": AUTHOR[0], "GIT_COMMITTER_EMAIL": AUTHOR[1]}
        if self._token:
            basic = base64.b64encode(f"x-access-token:{self._token}".encode()).decode()
            env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="http.extraHeader",
                       GIT_CONFIG_VALUE_0=f"Authorization: Basic {basic}")
        return env

    def _git(self, *args, check=True, binary=False, env=None):
        r = subprocess.run(["git", *args], cwd=self.folder, env={**self._env(), **(env or {})}, capture_output=True,
                           text=not binary, timeout=120)
        if check and r.returncode != 0:
            err = r.stderr if not binary else r.stderr.decode("utf-8", "replace")
            raise GitError(f"git {' '.join(args[:2])}: {err.strip()[:300]}")
        return r

    # ---- setup ---------------------------------------------------------------------------
    def is_repo(self):
        return (self.folder / ".git").exists()

    def init(self):
        """Make the data folder a git repo pointing at self.url (idempotent)."""
        self.folder.mkdir(parents=True, exist_ok=True)
        if not self.is_repo():
            self._git("init", "-q", "-b", BRANCH)
        remotes = self._git("remote").stdout.split()
        if self.url and "origin" not in remotes:
            self._git("remote", "add", "origin", self.url)
        elif self.url:
            self._git("remote", "set-url", "origin", self.url)

    # ---- state ---------------------------------------------------------------------------
    def fetch(self):
        """True if the remote answered."""
        return self._git("fetch", "-q", "origin", check=False).returncode == 0

    def remote_has_branch(self):
        return self._git("rev-parse", "--verify", "-q", f"origin/{BRANCH}", check=False).returncode == 0

    def head(self):
        r = self._git("rev-parse", "--verify", "-q", "HEAD", check=False)
        return r.stdout.strip() if r.returncode == 0 else None

    def merge_base(self):
        r = self._git("merge-base", "HEAD", f"origin/{BRANCH}", check=False)
        return r.stdout.strip() if r.returncode == 0 else None

    def is_ancestor(self, a, b):
        return self._git("merge-base", "--is-ancestor", a, b, check=False).returncode == 0

    def changed_paths(self, base, ref):
        """Files that differ between two commits (base None: every file in ref)."""
        if base is None:
            return self._git("ls-tree", "-r", "--name-only", ref).stdout.splitlines()
        return self._git("diff", "--name-only", base, ref).stdout.splitlines()

    def read(self, ref, path):
        """A file's bytes at a commit, or None if it doesn't exist there."""
        r = self._git("show", f"{ref}:{path}", check=False, binary=True)
        return r.stdout if r.returncode == 0 else None

    # ---- changes -------------------------------------------------------------------------
    def commit_all(self, message, paths=None):
        """Commit changes to `paths` (files or folders; None: everything). Returns True if there
        was anything to commit."""
        if paths is None:
            self._git("add", "-A")
        else:
            existing = [p for p in paths if (self.folder / p).exists()]
            gone = [p for p in paths if not (self.folder / p).exists()]
            if existing:
                self._git("add", "-A", "--", *existing)
            for p in gone:          # deleted since the last commit
                self._git("rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", p)
        if self._git("diff", "--cached", "--quiet", check=False).returncode == 0:
            return False
        self._git("commit", "-q", "-m", message)
        return True

    def fast_forward(self):
        self._git("merge", "-q", "--ff-only", f"origin/{BRANCH}")

    def take_remote_files(self):
        """Make the folder's files match HEAD (used right after moving HEAD to the remote)."""
        self._git("checkout", "-q", "--", ".")

    def move_head_to_remote(self):
        """Point this branch at the remote's commit, keeping the folder's files as they are."""
        self._git("reset", "-q", "--mixed", f"origin/{BRANCH}")

    def undo_last_commit(self):
        """Drop this computer's last, unpushed commit (a run claim that lost the race), keeping any
        edit saved to other files in the meantime."""
        self._git("reset", "-q", "--keep", "HEAD~1")

    def push(self):
        r = self._git("push", "-q", "origin", f"HEAD:{BRANCH}", check=False)
        if r.returncode == 0:
            return PushResult("ok")
        err = r.stderr.lower()
        if "rejected" in err or "fetch first" in err or "non-fast-forward" in err:
            return PushResult("rejected", r.stderr.strip()[:200])
        return PushResult("failed", r.stderr.strip()[:200])

    # ---- history (restore) ---------------------------------------------------------------
    def saved_times(self, limit=60):
        """When the data was saved, newest first (ISO times, UTC)."""
        r = self._git("log", f"-{limit}", "--date=format-local:%Y-%m-%dT%H:%M:%SZ", "--format=%cd", check=False,
                      env={"TZ": "UTC"})
        return list(dict.fromkeys(r.stdout.split()))

    def commit_before(self, when):
        """The last commit made at or before `when` (ISO time), or None."""
        r = self._git("rev-list", "-1", f"--before={when}", "HEAD", check=False)
        return r.stdout.strip() or None

    def checkout_files(self, ref):
        """Make the folder's tracked files match commit `ref` (new commit made by the caller)."""
        self._git("rm", "-r", "-q", "--cached", "--ignore-unmatch", ".")
        self._git("checkout", ref, "--", ".")
        tracked = set(self._git("ls-tree", "-r", "--name-only", ref).stdout.splitlines())
        for p in self._git("ls-files", "--others", "--exclude-standard").stdout.splitlines():
            if p not in tracked:
                (self.folder / p).unlink()
