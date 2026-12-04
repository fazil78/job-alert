"""The public app repo's releases (FR10): the newest version, and a copy of it to install from."""
import io
import os
import zipfile
from dataclasses import dataclass
from pathlib import Path

import requests

APP_REPO = "fazil78/job-alert"
API = "https://api.github.com"
MAX_BYTES = 50_000_000


@dataclass(frozen=True)
class Release:
    version: str
    zip_url: str


def parse_version(text):
    """"v1.2.0" -> (1, 2, 0); None when it isn't a plain version number."""
    try:
        return tuple(int(x) for x in text.removeprefix("v").split("."))
    except ValueError:
        return None


class Updates:
    def __init__(self, repo=None, api=API):
        self.repo, self.api = APP_REPO if repo is None else repo, api

    def newer_than(self, version):
        """The newest release if it is newer than `version`, else None (also before any release)."""
        if not self.repo:
            return None
        r = requests.get(f"{self.api}/repos/{self.repo}/releases/latest", timeout=15,
                         headers={"Accept": "application/vnd.github+json"})
        if r.status_code == 404:
            return None
        r.raise_for_status()
        tag = r.json().get("tag_name", "")
        new, old = parse_version(tag), parse_version(version)
        if not new or not old or new <= old:
            return None
        return Release(tag.removeprefix("v"), f"{self.api}/repos/{self.repo}/zipball/{tag}")

    def download(self, release, folder):
        """Unpack the release into `folder`; returns the folder holding install.py."""
        r = requests.get(release.zip_url, timeout=60, stream=True)
        r.raise_for_status()
        data = b""
        for chunk in r.iter_content(1 << 16):
            data += chunk
            if len(data) > MAX_BYTES:
                raise ValueError("the download is larger than expected")
        root = Path(os.path.realpath(folder))
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > 4 * MAX_BYTES:
                raise ValueError("the download is larger than expected")
            for i in z.infolist():
                if not Path(os.path.realpath(root / i.filename)).is_relative_to(root):
                    raise ValueError("the download contains an unsafe file path")
            z.extractall(root)
        found = sorted(root.glob("*/install.py"))
        if len(found) != 1:
            raise ValueError("the download isn't a Job Alert release")
        return found[0].parent
