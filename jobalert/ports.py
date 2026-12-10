"""
Ports: the interfaces the application needs from the outside world.

The core never touches these; the application layer calls them, and adapters/ implements
them (readers over HTTP, storage as JSON files; later GitHub and email). Anything that
satisfies a Protocol can be swapped in, which is also how tests use fakes.
"""
from typing import Iterator, Optional, Protocol

from .domain import CompanySource, Job
from .settings import Settings


class JobSource(Protocol):
    def fetch(self, company: CompanySource, titles: list[str], seen_urls: frozenset = frozenset()) -> list[Job]:
        """Open jobs at one company matching any of the titles (the source may return more;
        the filters decide). seen_urls: job pages already stored, which page-by-page sources
        may skip. Raises RateLimited when the site says "too many requests"."""

    def description(self, company: CompanySource, job: Job) -> str:
        """Full description text for one job."""

    def about(self, company: CompanySource, job: Job) -> dict:
        """Where one job is and when it was posted, read from the job's own page:
        {"locations": [...], "posted": "YYYY-MM-DD" or ""}, empty where the page doesn't say."""


class CompanyCatalog(Protocol):
    def companies(self) -> list[CompanySource]:
        """The companies to check (the shared list's ready companies)."""


class Connectivity(Protocol):
    def online(self) -> bool: ...


class BoardFinder(Protocol):
    def find(self, company: CompanySource) -> Optional[CompanySource]:
        """Where the company's careers page points now, if that board returns jobs."""


class SettingsStore(Protocol):
    def get(self) -> Settings: ...
    def save(self, settings: Settings) -> None: ...


class JobStore(Protocol):
    def of_company(self, company: str) -> dict: ...
    def save(self, company: str, records: dict) -> None: ...
    def companies(self) -> Iterator[str]: ...
    def all(self) -> Iterator[tuple]: ...
    def update(self, company: str, changes: dict) -> None: ...


class DescriptionStore(Protocol):
    def save(self, company: str, job_id: str, text: str) -> None: ...
    def get(self, company: str, job_id: str) -> str: ...
    def delete(self, company: str, job_id: str) -> bool: ...


class StatusStore(Protocol):
    def all(self) -> dict: ...
    def get(self, key: str) -> str: ...
    def set(self, key: str, status: str, at: str = None) -> None: ...


class NoteStore(Protocol):
    def all(self) -> dict: ...
    def get(self, key: str) -> str: ...
    def set(self, key: str, text: str, at: str = None) -> None: ...


class CompanyStore(Protocol):
    def get(self) -> dict: ...
    def states(self) -> dict: ...
    def save_states(self, states: dict) -> None: ...


class RunLog(Protocol):
    def get(self) -> dict: ...
    def record(self, where: str, summary: dict, at: str = None) -> None: ...
