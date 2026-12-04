"""Merging duplicate postings (FR14): two postings are the same job only when they have the
same company and the same requisition id from the job board. Descriptions are never compared."""


def merge_by_requisition(scored_jobs):
    """list[ScoredJob] -> the same list with duplicates folded into the first (highest-ranked)
    one, which gains the others' locations. Jobs without a requisition id are never merged."""
    out, first = [], {}
    for s in scored_jobs:
        key = (s.job.company, s.job.requisition_id) if s.job.requisition_id else None
        if key and key in first:
            keeper = first[key]
            keeper.extra_locations.extend(loc for loc in s.job.locations
                                          if loc not in keeper.job.locations and loc not in keeper.extra_locations)
            keeper.merged_ids.append(s.job.job_id)
            continue
        if key:
            first[key] = s
        out.append(s)
    return out
