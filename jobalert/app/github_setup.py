"""Use cases: connecting the person's GitHub repository, test emails, restore times (FR8, FR9, FR10)."""
import re

import requests

from ..adapters.github_api import GitHubAPI
from ..domain.errors import TokenRejected
from ..domain.timeutil import now_iso
from . import switching
from .alerts import test_alert
from .scheduled import github_remote
from .sync import sync
from .update import replace_workflows

REPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$")


def check_access(repo, token, api=GitHubAPI):
    """Can this token use this repository? {"ok", "message", "expires"}."""
    if not REPO.match(repo or ""):
        return {"ok": False, "message": "That doesn't look like a repository. It should read username/job-alert-data."}
    if not token:
        return {"ok": False, "message": "Paste the access token first."}
    if not re.fullmatch(r"[A-Za-z0-9_]{20,255}", token):
        return {"ok": False, "message": "That doesn't look like a complete token. Copy it again from GitHub."}
    gh = api(repo, token)
    try:
        found = gh.repository()
        expires = gh.token_expiry() if found else None
    except TokenRejected:
        return {"ok": False, "message": "GitHub didn't accept this token. It may have been copied incompletely, or it expired."}
    except requests.RequestException:
        return {"ok": False, "message": "GitHub couldn't be reached. Check your internet connection and try again."}
    if not found:
        return {"ok": False, "message": f"The token can't open {repo}. Check the repository's name, and that the token "
                                        "includes it under Only select repositories."}
    if not found["private"]:
        return {"ok": False, "message": f"{repo} is public, so anyone could read your notes. Make it private on GitHub, then check again."}
    if not found["can_write"]:
        return {"ok": False, "message": "The token can read the repository but not save to it. Set Contents to Read and write."}
    return {"ok": True, "message": "The token works.", "expires": expires.date().isoformat() if expires else ""}


def connect(install, repo, token, start_over=False, template=None):
    """Move this computer's data to the repository (or load what's already there).
    {"ok", "message", "had_settings"}. If it fails, nothing changes."""
    url = f"https://github.com/{repo}.git"
    result = switching.to_github(install.data, url, repo, token, start_over)
    if result.status != "ok":
        return {"ok": False, "message": result.detail or "GitHub couldn't be reached."}
    workflows = replace_workflows(install, template or install.base / "template", token)
    return {"ok": True, "workflows_ok": workflows in ("", "ok"),
            "message": "" if workflows in ("", "ok") else
            "Your jobs are in GitHub, but the email and cloud files couldn't be added. Give the token "
            "Workflows: Read and write, then replace it in Settings."}


def send_test(services, token):
    at = now_iso()
    test_alert(services.store, at)
    result = sync(github_remote(services, token), "Test notification")
    return {"ok": result.status == "ok", "at": at,
            "message": "" if result.status == "ok" else "GitHub couldn't be reached, so the test wasn't sent."}
