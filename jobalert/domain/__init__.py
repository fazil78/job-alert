"""
Domain: the plain data types every layer shares. No I/O and no dependencies on other layers.

    Job           one posting (job.py)
    FilteredJob   a job after the filters, with reasons (results.py)
    ScoredJob     a kept job with its score and breakdown (results.py)
    Place         one normalized location (results.py)
    CompanySource where a company posts its jobs (company.py)
    keys.py       company_key / job_key; errors.py: RateLimited
"""
from .company import CompanySource
from .job import Job
from .results import FilteredJob, Place, ScoredJob

__all__ = ["Job", "CompanySource", "FilteredJob", "ScoredJob", "Place"]
