"""The shared company list, as the CompanyCatalog port.

The app ships its own copy (shared_list.csv next to this file), written by
maintainer/publish_list.py from the maintainer's data/shared_list.csv.
"""
import csv
from pathlib import Path

from ...domain import CompanySource

DEFAULT_PATH = Path(__file__).resolve().parent / "shared_list.csv"


class SharedListCatalog:
    def __init__(self, path=DEFAULT_PATH):
        self._path = Path(path)

    def rows(self):
        """Every company on the list as it is in the file, readable or not."""
        with open(self._path, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def design_sponsors(self):
        """Names of companies that sponsored roles in the person's field (design)."""
        return {r["company"] for r in self.rows() if int(r["design_filings_3y"] or 0) > 0}

    def companies(self):
        """Every company with a working reader, in list order (best known first)."""
        with open(self._path, newline="", encoding="utf-8") as f:
            return [CompanySource(r["company"], r["source"], r["source_detail"],
                                  tuple(t.strip() for t in (r.get("industry") or "").split(";") if t.strip()),
                                  r.get("careers_url") or (f"https://{r['website']}" if r.get("website") else ""))
                    for r in csv.DictReader(f) if r["status"] == "ready"]
