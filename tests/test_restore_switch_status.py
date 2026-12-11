"""Restore, storage switching (both ways, with failure paths) and GitHub status checks."""
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobalert.adapters.git_remote import GitRemote  # noqa: E402
from jobalert.adapters.storage import Store, job_key  # noqa: E402
from jobalert.app.restore import restore  # noqa: E402
from jobalert.app.status import check_status  # noqa: E402
from jobalert.app.switching import to_github, to_local  # noqa: E402
from jobalert.app.sync import sync  # noqa: E402
from jobalert.domain.errors import TokenRejected  # noqa: E402

K = job_key("Acme", "1")


class Repo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bare = self.root / "repo.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.bare)], check=True)
        self.url = self.bare.as_uri()
        self.bad_url = (self.root / "nowhere.git").as_uri()

    def tearDown(self):
        self.tmp.cleanup()


class RestoreTest(Repo):
    def test_restore_to_a_date_as_a_new_change(self):
        folder = self.root / "data"
        remote = GitRemote(folder, url=self.url)
        remote.init()
        store = Store(folder)
        store.statuses.set(K, "Saved")
        env = {"GIT_COMMITTER_DATE": "2026-11-01T10:00:00Z", "GIT_AUTHOR_DATE": "2026-11-01T10:00:00Z"}
        subprocess.run(["git", "add", "-A"], cwd=folder, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "day 1"], cwd=folder,
                       check=True, env={**__import__("os").environ, **env})
        sync(remote)
        store.statuses.set(K, "Dismissed")                       # a later mistake
        sync(remote)
        result = restore(remote, "2026-11-02T00:00:00Z")
        self.assertEqual(result.status, "ok")
        self.assertEqual(Store(folder).statuses.get(K), "Saved")
        log = subprocess.run(["git", "log", "--format=%s"], cwd=folder, capture_output=True, text=True).stdout
        self.assertTrue(log.startswith("Restore to 2026-11-02"))  # saved as a new change: can be undone
        self.assertEqual(restore(remote, "2020-01-01T00:00:00Z").status, "no_history")


class SwitchTest(Repo):
    def local_data(self, name="data"):
        folder = self.root / name
        Store(folder).statuses.set(K, "Applied")
        return folder

    def test_local_to_github_move_and_back(self):
        folder = self.local_data()
        r = to_github(folder, self.url, "me/data")
        self.assertEqual((r.status, r.storage), ("ok", "github"))
        self.assertEqual(Store(folder).settings.get().app.github_repo, "me/data")
        other = self.root / "other"                               # a second computer sees the data
        rem = GitRemote(other, url=self.url)
        rem.init()
        sync(rem)
        self.assertEqual(Store(other).statuses.get(K), "Applied")
        back = to_local(folder, self.url)
        self.assertEqual((back.status, back.storage), ("ok", "local"))
        self.assertFalse((folder / ".git").exists())
        self.assertEqual(Store(folder).statuses.get(K), "Applied")

    def test_local_to_github_unreachable_stays_local_untouched(self):
        folder = self.local_data()
        r = to_github(folder, self.bad_url, "me/data")
        self.assertEqual((r.status, r.storage), ("github_unreachable", "local"))
        self.assertFalse((folder / ".git").exists())
        self.assertEqual(Store(folder).statuses.get(K), "Applied")
        self.assertEqual(Store(folder).settings.get().app.storage, "local")

    def test_local_to_github_start_over_keeps_a_backup(self):
        folder = self.local_data()
        r = to_github(folder, self.url, "me/data", start_over=True)
        self.assertEqual(r.status, "ok")
        self.assertEqual(Store(folder).statuses.get(K), "New")
        self.assertEqual(Store(r.backup).statuses.get(K), "Applied")

    def test_github_to_local_unreachable_then_start_over(self):
        folder = self.local_data()
        to_github(folder, self.url, "me/data")
        r = to_local(folder, self.bad_url)
        self.assertEqual((r.status, r.storage), ("github_unreachable", "github"))
        r = to_local(folder, self.bad_url, start_over=True)
        self.assertEqual((r.status, r.storage), ("ok", "local"))
        self.assertEqual(Store(r.backup).statuses.get(K), "Applied")


class FakeAPI:
    def __init__(self, expiry=None, minutes=0, reject=False):
        self.expiry, self.minutes, self.reject = expiry, minutes, reject

    def token_expiry(self):
        if self.reject:
            raise TokenRejected("401")
        return self.expiry

    def actions_minutes_used(self, now):
        return self.minutes


class StatusTest(unittest.TestCase):
    NOW = "2026-11-30T10:00:00Z"

    def test_token_expiry_warning_from_three_weeks(self):
        soon = check_status(FakeAPI(datetime(2026, 12, 15, tzinfo=timezone.utc)), self.NOW)
        self.assertEqual(soon.token_problem, "expires_soon")
        self.assertIn("expires in 14 days", soon.messages[0])
        later = check_status(FakeAPI(datetime(2027, 3, 1, tzinfo=timezone.utc)), self.NOW)
        self.assertEqual(later.token_problem, "")
        self.assertEqual(check_status(FakeAPI(None), self.NOW).token_problem, "")       # no expiry date

    def test_expired_token(self):
        self.assertEqual(check_status(FakeAPI(reject=True), self.NOW).token_problem, "expired")

    def test_minutes_warning_at_ten_percent_left(self):
        self.assertEqual(check_status(FakeAPI(minutes=1700), self.NOW).minutes_problem, "")
        self.assertEqual(check_status(FakeAPI(minutes=1800), self.NOW).minutes_problem, "low")


if __name__ == "__main__":
    unittest.main()
