"""Turning saved settings (plain JSON) into typed, immutable config objects, and back.

Config classes are frozen dataclasses whose field defaults are the setting defaults.
from_dict() refuses unknown keys, so a misspelled setting can't be saved or loaded silently.
"""
import dataclasses


def from_dict(cls, data, path=""):
    """Build config `cls` from a dict; missing keys take their defaults."""
    data = data or {}
    names = {f.name: f for f in dataclasses.fields(cls)}
    unknown = set(data) - set(names)
    if unknown:
        raise KeyError(f"unknown settings in {path.rstrip('.') or cls.__name__}: {sorted(unknown)}")
    values = {}
    for name, value in data.items():
        f = names[name]
        if dataclasses.is_dataclass(f.type):
            values[name] = from_dict(f.type, value, f"{path}{name}.")
        elif isinstance(_default(f), tuple):
            values[name] = tuple(value)
        else:
            values[name] = value
    return cls(**values)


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
