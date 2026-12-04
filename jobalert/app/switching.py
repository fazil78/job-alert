"""Use case: switching storage between this computer and GitHub, both ways (FR9).

Every switch offers two choices: move the existing data, or start over from scratch.
    local -> GitHub, move:     the data is pushed to the repo. If GitHub can't be reached,
                               nothing changes: the person stays on local storage, data untouched.
    local -> GitHub, start over: the current folder is kept aside as a backup; the repo's
                               data (or an empty start) becomes the data.
    GitHub -> local, move:     a last sync, then the folder stops being linked to GitHub. If GitHub
                               can't be reached, the person can fix access and try again, or start over.
    GitHub -> local, start over: always possible, reachable or not; the old folder is kept as a backup.
Backups are never deleted automatically.
"""
import shutil
from dataclasses import dataclass
from pathlib import Path

from ..adapters.git_remote import GitRemote
from ..adapters.storage import Store
from ..domain.timeutil import now_iso
from .sync import sync


@dataclass
class SwitchResult:
    status: str          # "ok" | "github_unreachable" | "failed"
    storage: str         # where the data is now: "local" | "github"
    backup: str = ""     # folder kept aside, if any
    detail: str = ""


def _backup(folder):
    folder = Path(folder)
    if not folder.exists():
        return ""
    target = folder.with_name(f"{folder.name}.backup-{now_iso().replace(':', '')}")
    folder.rename(target)
    return str(target)


def _set_storage(folder, storage, repo=""):
    store = Store(folder)
    store.settings.save(store.settings.get().changed("app", storage=storage, github_repo=repo))


def to_github(folder, url, repo, token=None, start_over=False):
    folder = Path(folder)
    created_git = not (folder / ".git").exists()
    backup = _backup(folder) if start_over else ""
    remote = GitRemote(folder, url=url, token=token)
    remote.init()
    result = sync(remote)
    if result.status != "ok":
        # stay on local storage with the data unchanged
        if start_over:
            shutil.rmtree(folder)
            Path(backup).rename(folder)
        elif created_git:
            shutil.rmtree(folder / ".git")
        return SwitchResult("github_unreachable", "local", detail=result.detail)
    _set_storage(folder, "github", repo)
    sync(remote, "Switched storage to GitHub")
    return SwitchResult("ok", "github", backup)


def to_local(folder, url, token=None, start_over=False):
    folder = Path(folder)
    if start_over:
        backup = _backup(folder)
        _set_storage(folder, "local")
        return SwitchResult("ok", "local", backup)
    remote = GitRemote(folder, url=url, token=token)
    remote.init()
    result = sync(remote, "Last sync before switching to this computer")
    if result.status != "ok":
        return SwitchResult("github_unreachable", "github", detail=result.detail)
    shutil.rmtree(folder / ".git")
    _set_storage(folder, "local")
    return SwitchResult("ok", "local")
