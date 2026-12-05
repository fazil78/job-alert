"""settings.json: the person's Settings (FR10), saved in sections (app, filters, scoring).

The file also records when it was saved ("saved_at"), so two computers' copies can be
merged by keeping the later one.

A newer version of the app (on another computer) may have saved settings this one doesn't
know: they are skipped when reading and written back unchanged when saving.
"""
from ...domain.configs import deep_merge, extras
from ...domain.timeutil import now_iso
from ...settings import Settings

FILE = "settings.json"


class SettingsRepo:
    def __init__(self, files):
        self._files = files
        self.problems = []

    def get(self):
        """The saved Settings; anything never saved, or not understood, takes its default."""
        self.problems = []                 # saved values this version couldn't use
        return Settings.from_dict(self._saved(), lenient=True, problems=self.problems)

    def _saved(self):
        data = self._files.read(FILE, {})
        data = dict(data) if isinstance(data, dict) else {}
        data.pop("saved_at", None)
        return data

    def save(self, settings, at=None):
        kept = extras(Settings, self._saved())
        self._files.write(FILE, {**deep_merge(kept, settings.to_dict()), "saved_at": at or now_iso()})
