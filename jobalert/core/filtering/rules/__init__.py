"""Filter rules. Each module has the same interface:

    apply(result: FilteredJob, config: FilterConfig) -> None
        notes a reason on `result`, or drops it with one.
"""
from . import experience, location, sponsorship, title

# Run order: cheap title checks first, then the description-based rules.
ORDER = (title, experience, location, sponsorship)

__all__ = ["ORDER", "title", "experience", "location", "sponsorship"]
