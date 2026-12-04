"""Where Job Alert lives on this computer.

Never inside iCloud, Documents or Desktop: macOS can stop background jobs from reading those.
"""
import json
import sys
from pathlib import Path

from ..storage.files import write_atomic

DEFAULT_PORT = 47811


def default_base():
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "JobAlert"
    return Path.home() / ".local" / "share" / "job-alert"


class Install:
    def __init__(self, base=None, home=None):
        self.base = Path(base) if base else default_base()
        self.home = Path(home) if home else Path.home()     # tests use a temporary home
        self.data = self.base / "data"
        self.logs = self.base / "logs"
        self.python = self.base / "venv" / "bin" / "python"
        self.pending = self.base / "pending"                # touched when a change needs pushing
        self._file = self.base / "install.json"

    def info(self):
        return json.loads(self._file.read_text()) if self._file.exists() else {}

    def save(self, **changes):
        write_atomic(self._file, json.dumps({**self.info(), **changes}, indent=1) + "\n")

    @property
    def port(self):
        return self.info().get("port", DEFAULT_PORT)

    def make_folders(self):
        for folder in (self.base, self.data, self.logs):
            folder.mkdir(parents=True, exist_ok=True)
        self.pending.touch()
