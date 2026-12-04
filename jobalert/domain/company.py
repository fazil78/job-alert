"""CompanySource: where one company posts its jobs (a row of the shared company list)."""
from dataclasses import dataclass


@dataclass(frozen=True)
class CompanySource:
    name: str
    source: str        # reader name, e.g. "greenhouse", "oracle", "custom reader"
    detail: str        # the reader's config: a slug/URL, or a JSON object as text
    industries: tuple = ()
    careers_url: str = ""    # the company's careers page, re-read by the weekly quiet-company check
