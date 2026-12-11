"""
Job Alert, structured as ports and adapters (see docs/code-structure.md).

    domain/      plain data types shared by every layer (Job, FilteredJob, ScoredJob, ...)
    core/        pure job-matching logic: filtering.apply(), scoring.rank()
    settings.py  the typed Settings object, combining each part's config
    ports.py     interfaces the application needs from the outside world
    adapters/    implementations of the ports: readers (HTTP), storage (JSON files)
    app/         use cases and the composition root

Dependencies point inward: app -> adapters/ports -> core -> domain. The core never
imports adapters or app.
"""

import warnings

# macOS's own Python 3.9 is built with LibreSSL; urllib3 warns about it on every start, but
# HTTPS works (TLS 1.2), so the warning only clutters the logs.
warnings.filterwarnings("ignore", message="urllib3 v2 only supports OpenSSL")

__version__ = "0.2.16"
