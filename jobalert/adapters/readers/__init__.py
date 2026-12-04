"""
Readers adapter: fetch a company's open jobs from wherever it posts them.
Implements the JobSource port (jobalert/ports.py) as ReaderJobSource.

    read(source, detail, query, company) -> list[Job]

`source` / `detail` are the `source` / `source_detail` columns of data/shared_list.csv.
The app and maintainer/verify_readers.py both call read(), so the check runs exactly
the code the app runs.

Layout (one module per job system; each registers itself in registry.py):
    boards/      Greenhouse, Lever, Ashby, SmartRecruiters, Workday, schema.org pages
    platforms/   shared hiring platforms (Oracle, Phenom, Eightfold, UKG, Taleo, ...)
    employers/   single big employers (Amazon, Google, Apple, Microsoft, Netflix, TikTok)
    generic/     job sitemaps and plain careers pages
Shared helpers: registry.py, limits.py, text.py, jsonld.py; requests go through jobalert/adapters/http.py.
"""
from . import boards, employers, generic, platforms  # importing the packages registers every reader
from .registry import get_reader, read, read_titles, reader_names
from .source import ReaderJobSource

__all__ = ["boards", "employers", "generic", "platforms", "get_reader", "read", "read_titles", "reader_names",
           "ReaderJobSource"]
