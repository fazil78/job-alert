"""Job: one posting, the shape every job source returns."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Job:
    company: str
    job_id: str
    title: str
    url: str
    locations: tuple = ()     # place strings as the board gives them
    posted: str = ""          # ISO date if the source gives one
    description: str = ""     # may be a summary; the full text is fetched for new jobs
    requisition_id: str = ""

    def __post_init__(self):
        # sources pass lists; keep the job immutable and hashable
        object.__setattr__(self, "locations", tuple(self.locations or ()))
        object.__setattr__(self, "job_id", str(self.job_id))
