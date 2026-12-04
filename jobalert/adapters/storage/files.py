"""Reading and writing the data folder's files safely."""
import json
import os
import tempfile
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


class JsonFiles:
    """JSON files under one folder, addressed by relative path."""

    def __init__(self, root):
        self.root = Path(root)

    def read(self, rel, default):
        p = self.root / rel
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default

    def write(self, rel, obj):
        write_atomic(self.root / rel, to_json(obj))

    def glob(self, pattern):
        return sorted(self.root.glob(pattern))
