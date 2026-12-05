"""Data-format version and upgrades (FR10: an update upgrades the user's data files)."""
FORMAT = 1
FORMAT_FILE = "format.json"

# format N -> N+1: function(store). None yet; FORMAT 1 is the first format.
MIGRATIONS = {}


class FormatTooNew(Exception):
    """The data folder was written by a newer version of the app (one this version can't read
    safely): the Store opens it read-only and checks wait for the update."""


def ensure_current(store):
    """Stamp a new folder with FORMAT, or bring an older one up to it one step at a time."""
    found = store.files.read(FORMAT_FILE, None)
    if found is None:
        store.files.write(FORMAT_FILE, {"format": FORMAT})
        return
    version = found.get("format", 0)
    if version > FORMAT:
        raise FormatTooNew(f"data format {version} is newer than this app ({FORMAT}); update the app")
    while version < FORMAT:
        MIGRATIONS[version](store)
        version += 1
        store.files.write(FORMAT_FILE, {"format": version})
