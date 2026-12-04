"""One check at a time on this computer. The lock ends with the process, so a crash can't leave it stuck."""
import fcntl
from contextlib import contextmanager


@contextmanager
def single_run(path):
    """Yields True if we hold the lock, False if another check is running."""
    with open(path, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True
