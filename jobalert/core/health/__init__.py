"""
Company health (FR12): broken companies, connection failures, defunct companies, quiet companies.

Interface (pure functions over CompanyHealth):
    apply_outcome(health, outcome, now, found_new) -> (CompanyHealth, event)
    is_connection_failure(outcomes) -> bool
    quiet_due(healths, now) -> list[str]
"""
from .outcomes import FAILED, OK, SKIPPED, apply_outcome, is_connection_failure, note_refusal
from .quiet import QUIET_DAYS, RECHECK_DAYS, quiet_due
from .state import BROKEN_AFTER_DAYS, CompanyHealth

__all__ = ["CompanyHealth", "apply_outcome", "is_connection_failure", "note_refusal", "quiet_due",
           "OK", "FAILED", "SKIPPED", "BROKEN_AFTER_DAYS", "QUIET_DAYS", "RECHECK_DAYS"]
