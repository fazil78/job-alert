"""settings.json: the person's Settings (FR10), saved in sections (app, filters, scoring).

The file also records when it was saved ("saved_at"), so two computers' copies can be
merged by keeping the later one.
"""
from ...domain.timeutil import now_iso
from ...settings import Settings

FILE = "settings.json"


class SettingsRepo:
    def __init__(self, files):
        self._files = files

    def get(self):
        """The saved Settings; anything never saved takes its default. Unknown keys raise KeyError."""
        data = dict(self._files.read(FILE, {}))
        data.pop("saved_at", None)
        return Settings.from_dict(data)

    def save(self, settings, at=None):
        self._files.write(FILE, {**settings.to_dict(), "saved_at": at or now_iso()})
