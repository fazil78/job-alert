"""run_claim.json: who ran last and when (FR9 Q9.4 run hand-over)."""
FILE = "run_claim.json"


class ClaimRepo:
    def __init__(self, files):
        self._files = files

    def get(self):
        return self._files.read(FILE, {"at": "", "by": ""})

    def set(self, at, by):
        self._files.write(FILE, {"at": at, "by": by})
