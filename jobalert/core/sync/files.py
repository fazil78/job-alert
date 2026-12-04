"""Which merge rule applies to which data file."""
from .merges import later_file, later_wins_by_key, merge_companies, merge_job_records, merge_runs


def merge_json(path, mine, theirs):
    """Combine two parsed copies of the data file at `path` (relative to the data folder)."""
    if path in ("statuses.json", "notes.json"):
        return later_wins_by_key(mine, theirs)
    if path == "settings.json":
        return later_file(mine, theirs, "saved_at")
    if path == "companies.json":
        return merge_companies(mine, theirs)
    if path == "runs.json":
        return merge_runs(mine, theirs)
    if path == "run_claim.json":
        return later_file(mine, theirs, "at")
    if path == "format.json":
        return mine if mine.get("format", 0) >= theirs.get("format", 0) else theirs
    if path.startswith("jobs/"):
        return {"company": mine.get("company") or theirs.get("company"),
                "jobs": merge_job_records(mine.get("jobs", {}), theirs.get("jobs", {}))}
    return mine   # unknown files: this computer's copy


def merge_text(path, mine, theirs):
    """Text files (saved descriptions): the same job's text; keep whichever copy has one."""
    return mine or theirs
