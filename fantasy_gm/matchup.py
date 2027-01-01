"""Chance that one roster beats another in each category.

Two projected team totals give a gap. ERROR says how far such gaps usually end up from the
real ones, so the chance of winning is the normal probability that the gap keeps its sign.
"""

import math

import numpy as np

from .categories import CATEGORIES
from .data import STATS

COLUMNS = list(STATS)
# Typical miss of the projected weekly gap between two teams. Measured by backtest.py on 2025-26.
ERROR = {
    "FG%": 0.0377,
    "FT%": 0.0627,
    "3PTM": 15.6,
    "PTS": 112.0,
    "REB": 39.8,
    "AST": 29.7,
    "ST": 10.3,
    "BLK": 8.39,
    "TO": 15.5,
}
normal_cdf = np.vectorize(lambda z: 0.5 * math.erfc(-z / math.sqrt(2)), otypes=[float])


def lines(totals):
    """Nine numbers per team from its summed stats. More is always better, so TO is negative.

    The last axis of totals follows STATS. Percentages without an attempt are missing.
    """
    stat = {name: totals[..., i] for i, name in enumerate(COLUMNS)}
    with np.errstate(divide="ignore", invalid="ignore"):
        shares = [
            np.where(stat[tried] > 0, stat[made] / stat[tried], np.nan)
            for made, tried in (("fgm", "fga"), ("ftm", "fta"))
        ]
    rest = [stat[name] for name in ("3ptm", "pts", "reb", "ast", "st", "blk")]
    return np.stack([*shares, *rest, -stat["to"]], axis=-1).astype(float)


def win_chances(mine, others, error=None):
    """Average chance of winning each category against the other teams.

    mine is one team or many (... x stats), others is teams x stats, both as weekly totals.
    A category that one side cannot fill counts as even.
    """
    error = error or ERROR
    spread = np.array([error[c] for c in CATEGORIES])
    gap = lines(mine)[..., None, :] - lines(others)
    return normal_cdf(np.nan_to_num(gap / spread)).mean(axis=-2)
