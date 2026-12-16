"""CompanyHealth: what the run remembers about one company between runs (FR12)."""
from dataclasses import asdict, dataclass, field

BROKEN_AFTER_DAYS = 3        # Q12.1: broken after failing on 3 consecutive days


@dataclass
class CompanyHealth:
    failed_days: list = field(default_factory=list)   # distinct dates of failed runs since the last success
    defunct: bool = False                             # set aside by the user; still tried, left out of emails
    last_ok: str = ""                                 # last successful fetch (ISO time)
    last_new: str = ""                                # last time a new job was seen
    last_quiet_check: str = ""                        # last weekly quiet-company check
    skipped_days: list = field(default_factory=list)  # distinct dates this computer was refused (429) since the last success
    needs_reader: bool = False                        # the quiet check found no board it can read

    @property
    def broken(self):
        return len(self.failed_days) >= BROKEN_AFTER_DAYS

    @property
    def unread(self):
        """Refused ("too many requests") on enough days without one good read in between. Not a failure:
        the site works, so it isn't "broken", but its new jobs are being missed."""
        days = {d for d in [*self.skipped_days, *self.failed_days] if d > self.last_ok[:10]}
        return bool(self.skipped_days) and len(days) >= BROKEN_AFTER_DAYS and not self.broken

    @classmethod
    def from_dict(cls, data):
        return cls(**{k: v for k, v in (data or {}).items() if k in cls.__dataclass_fields__})

    def to_dict(self):
        return asdict(self)
