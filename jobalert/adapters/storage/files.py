"""Reading and writing the data folder's files safely."""
import fcntl
import json
import os
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path


def write_atomic(path, text):
    """Write text so that a crash leaves either the old file or the new one, never a mix:
    write a temporary file in the same folder, flush it to disk, then rename it over the old one."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def to_json(obj):
    """Stable, readable JSON (sorted keys, one item per line) so git diffs stay small."""
    return json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


_held = threading.local()


@contextmanager
def data_lock(root):
    """Hold the data folder for a moment, across processes: read-change-write edits and the part of
    a sync that rewrites files take turns. The same thread may take it again inside."""
    root = Path(root).resolve()
    depth = getattr(_held, "depth", None) or {}
    _held.depth = depth
    if depth.get(root):
        depth[root] += 1
        try:
            yield
        finally:
            depth[root] -= 1
        return
    root.parent.mkdir(parents=True, exist_ok=True)
    with open(root.parent / f".{root.name}.lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        depth[root] = 1
        try:
            yield
        finally:
            depth[root] = 0


class JsonFiles:
    """JSON files under one folder, addressed by relative path."""

    def __init__(self, root):
        self.root = Path(root)

    def lock(self):
        return data_lock(self.root)

    def read(self, rel, default):
        p = self.root / rel
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default

    read_only = ""         # why writes are refused (data from a newer format), or ""

    def write(self, rel, obj):
        if self.read_only:
            from .data_format import FormatTooNew
            raise FormatTooNew(self.read_only)
        write_atomic(self.root / rel, to_json(obj))

    def glob(self, pattern):
        return sorted(self.root.glob(pattern))
