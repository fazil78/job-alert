"""notes.json: each job's free-text note, timestamped (FR14)."""
from ...domain.timeutil import now_iso

FILE = "notes.json"


class NotesRepo:
    def __init__(self, files):
        self._files = files

    def all(self):
        return self._files.read(FILE, {})

    def get(self, key):
        return self.all().get(key, {}).get("text", "")

    def set(self, key, text, at=None):
        with self._files.lock():
            records = self.all()
            records[key] = {"text": text, "at": at or now_iso()}
            self._files.write(FILE, records)

    def replace_all(self, records):
        self._files.write(FILE, records)
