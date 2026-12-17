"""runs.json: run history, and the last laptop and cloud run times (NFR1)."""
from ...domain.timeutil import now_iso

FILE = "runs.json"
KEEP = 200


class RunsRepo:
    def __init__(self, files):
        self._files = files

    def get(self):
        return self._files.read(FILE, {"last_laptop": "", "last_cloud": "", "history": []})

    def record(self, where, summary, at=None, keep=KEEP):
        """where: 'laptop' or 'cloud'; summary: small dict of counts. Keeps the last `keep` runs."""
        with self._files.lock():
            runs = self.get()
            at = at or now_iso()
            # a paused or offline run didn't check anything, so the other runner mustn't think it did;
            # a Re-check of one company isn't the scheduled check either, so it doesn't move the next one
            if summary.get("status", "ok") == "ok" and not summary.get("only"):
                runs[f"last_{where}"] = at
            runs["history"] = (runs["history"] + [{"at": at, "where": where, **summary}])[-keep:]
            self._files.write(FILE, runs)
