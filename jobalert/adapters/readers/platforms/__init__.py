"""Hiring platforms many employers share (one module per platform).

Each module's docstring gives the config it needs and the address it reads.
"""
from . import (  # importing registers the readers
    adp, avature, bamboohr, breezy, eightfold, gem, icims, jazzhr, jibe, jobvite, keka, mcloud, oracle,
    paradox, paylocity, phenom, radancy, rippling, rmk,
    taleo, ukg, workable,
)

__all__ = [
    "adp", "avature", "bamboohr", "breezy", "eightfold", "gem", "icims", "jazzhr", "jibe", "jobvite", "keka",
    "mcloud", "oracle", "paradox", "paylocity", "phenom", "radancy", "recruitee",
    "rippling", "rmk", "taleo", "ukg", "workable",
]
