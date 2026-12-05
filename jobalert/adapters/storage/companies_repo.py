"""companies.json: the person's company changes and per-company run state (FR11, FR12).

    excluded / added / merges / tags   the person's own changes, applied on top of the shared list
    checked[company]                   the day the person last looked at its jobs page themselves (FR15)
    separate                           pairs of names the person said are different companies
    boards[company]                    {source, detail}: a board the weekly check found the company moved to
    prefs_at                           when those changes were last made (sync: the later change wins)
    state[company]                     the company's health (core.health.CompanyHealth as a dict)
"""
import copy

from ...domain.timeutil import now_iso

FILE = "companies.json"
EMPTY = {"excluded": [], "added": [], "merges": [], "tags": {}, "boards": {}, "checked": {}, "separate": [], "prefs_at": "", "state": {}}


class CompaniesRepo:
    def __init__(self, files):
        self._files = files

    def get(self):
        return {**copy.deepcopy(EMPTY), **self._files.read(FILE, {})}

    def change(self, edit, at=None):
        """Change the person's company preferences with a function that edits the dict in place."""
        with self._files.lock():
            data = self.get()
            edit(data)
            data["prefs_at"] = at or now_iso()
            self._files.write(FILE, data)

    def states(self):
        """{company: health dict} for every company with stored health."""
        return dict(self.get()["state"])

    def save_states(self, states):
        """Replace the stored health of the given companies in one write (preferences untouched).
        Details this version doesn't know (saved by a newer version) are kept."""
        with self._files.lock():
            data = self.get()
            for name, h in states.items():
                data["state"][name] = {**data["state"].get(name, {}), **h}
            self._files.write(FILE, data)
