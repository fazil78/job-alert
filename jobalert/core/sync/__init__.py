"""
Sync merge rules (FR9 Q9.3): combine two copies of the data folder, file by file, so two
computers and the cloud can share one repository. Pure functions; the git work is in
adapters/git_remote.py and the flow in app/sync.py.

    merge_json(path, mine, theirs) -> merged    one data file
    merge_text(path, mine, theirs) -> merged    saved descriptions
"""
from .files import merge_json, merge_text
from .merges import later_file, later_wins_by_key, merge_companies, merge_job_record, merge_job_records, merge_runs

__all__ = ["merge_json", "merge_text", "later_wins_by_key", "later_file", "merge_job_record", "merge_job_records",
           "merge_companies", "merge_runs"]
