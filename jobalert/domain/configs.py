"""Turning saved settings (plain JSON) into typed, immutable config objects, and back.

Config classes are frozen dataclasses whose field defaults are the setting defaults.
from_dict() refuses unknown keys, so a misspelled setting can't be saved silently.

Saved settings are read with lenient=True instead: they may come from a newer version of the
app (on another computer), so settings this version doesn't know are skipped (and kept in the
file by extras()), and a value of the wrong kind falls back to its default. A version
mismatch never stops the app.
"""
import dataclasses


def from_dict(cls, data, path="", lenient=False, problems=None):
    """Build config `cls` from a dict; missing keys take their defaults.

    lenient: skip unknown keys and values of the wrong kind (noted in `problems`, a list)
    instead of raising."""
    data = data if isinstance(data, dict) else {}
    names = {f.name: f for f in dataclasses.fields(cls)}
    unknown = set(data) - set(names)
    if unknown and not lenient:
        raise KeyError(f"unknown settings in {path.rstrip('.') or cls.__name__}: {sorted(unknown)}")
    values = {}
    for name, value in data.items():
        f = names.get(name)
        if f is None:
            continue
        if lenient and not _fits(f, value):
            if problems is not None:
                problems.append(f"{path}{name}: {value!r} isn't understood; using the default")
            continue
        if dataclasses.is_dataclass(f.type):
            values[name] = from_dict(f.type, value, f"{path}{name}.", lenient, problems)
        elif isinstance(_default(f), tuple):
            values[name] = tuple(tuple(v) if isinstance(v, list) else v for v in value)
        else:
            values[name] = value
    return cls(**values)


def _fits(f, value):
    """Whether a saved value is the kind of value the setting holds."""
    default = _default(f)
    if dataclasses.is_dataclass(f.type):
        return isinstance(value, dict)
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, (int, float)):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        return isinstance(value, int) or isinstance(default, float) or value == int(value)
    if isinstance(default, str):
        return isinstance(value, str)
    if isinstance(default, tuple):
        return isinstance(value, (list, tuple))
    if isinstance(default, dict):
        return isinstance(value, dict)
    return True


def extras(cls, data):
    """The parts of saved `data` that config `cls` doesn't know (settings from a newer version),
    nested the same way, so they can be written back unchanged."""
    if not isinstance(data, dict):
        return {}
    names = {f.name: f for f in dataclasses.fields(cls)}
    out = {}
    for key, value in data.items():
        f = names.get(key)
        if f is None:
            out[key] = value
        elif dataclasses.is_dataclass(f.type) and isinstance(value, dict):
            inner = extras(f.type, value)
            if inner:
                out[key] = inner
    return out


def deep_merge(base, over):
    """`over` laid on top of `base`, nested dicts combined."""
    out = dict(base)
    for key, value in over.items():
        out[key] = deep_merge(out[key], value) if isinstance(value, dict) and isinstance(out.get(key), dict) \
            else value
    return out


def to_dict(config):
    """Config object -> plain JSON-ready dict (tuples become lists)."""
    out = {}
    for f in dataclasses.fields(config):
        value = getattr(config, f.name)
        if dataclasses.is_dataclass(value):
            out[f.name] = to_dict(value)
        elif isinstance(value, tuple):
            out[f.name] = list(value)
        elif isinstance(value, dict):
            out[f.name] = dict(value)
        else:
            out[f.name] = value
    return out


def _default(f):
    if f.default is not dataclasses.MISSING:
        return f.default
    if f.default_factory is not dataclasses.MISSING:
        return f.default_factory()
    return None
