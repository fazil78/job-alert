"""Run the rules over a list of jobs."""
from ...domain import FilteredJob
from .rules import ORDER, title


def check(job, config):
    """Filter one job: run the rules in order, stopping at the first drop."""
    result = FilteredJob(job)
    for rule in ORDER:
        rule.apply(result, config)
        if not result.keep:
            break
    return result


def title_matches(jobs, config):
    """Jobs whose title passes the title rule. Cheap (no description needed), so the run
    uses it to decide which new jobs are worth fetching a full description for."""
    return [job for job in jobs if title.title_match(job.title, config)[0]]


def apply(jobs, config):
    """Filter a list of jobs. Returns a FilteredJob for every job, kept or dropped, in input order."""
    return [check(job, config) for job in jobs]
