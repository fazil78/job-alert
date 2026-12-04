"""descriptions/<company>__<job id>.txt: saved description text of matched jobs (FR14)."""
import re

from .files import write_atomic
from ...domain.keys import company_key

FOLDER = "descriptions"


class DescriptionsRepo:
    def __init__(self, files):
        self._folder = files.root / FOLDER
        self._folder.mkdir(parents=True, exist_ok=True)

    def _path(self, company, job_id):
        safe_id = re.sub(r"[^A-Za-z0-9._-]+", "_", str(job_id))[:120]
        return self._folder / f"{company_key(company)}__{safe_id}.txt"

    def save(self, company, job_id, text):
        write_atomic(self._path(company, job_id), text)

    def get(self, company, job_id):
        p = self._path(company, job_id)
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def delete(self, company, job_id):
        """True if a description was deleted."""
        p = self._path(company, job_id)
        if p.exists():
            p.unlink()
            return True
        return False
