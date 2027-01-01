"""Is it worth giving up a category?

Every plan plays the same game: make the few best moves, one after the other, where best counts
only the categories that the plan still fights for. All nine categories then decide how good the
roster has become, so a plan that gives up a category pays for it. backtest.py follows such plans
through real seasons: giving up a category did not win more than staying balanced.
"""

import numpy as np

from .categories import CATEGORIES
from .matchup import win_chances

MOVES = 3  # trades and pickups that a manager can hope to make soon
# In a 9-category league a swap is close to zero-sum, so very few help both teams. A loss this
# small is far inside the week-to-week noise, and counts as about even for the partner.
ABOUT_EVEN = 0.05


def fights(punt):
    """1 for every category that still counts, 0 for those given up."""
    return np.array([c not in punt for c in CATEGORIES], dtype=float)


def best_move(rosters, free, me, counts):
    """The best one-for-one move: (gain, partner or None for a free agent, mine, theirs)."""
    totals = np.array([r.sum(axis=0) for r in rosters])
    others = [t for t in range(len(rosters)) if t != me]
    best = (0.0, None, None, None)
    if len(free):
        before = win_chances(totals[me], totals[others]) @ counts
        after = win_chances(totals[me] + free[None] - rosters[me][:, None], totals[others])
        gain = after @ counts - before
        i, j = np.unravel_index(gain.argmax(), gain.shape)
        best = (float(gain[i, j]), None, int(i), int(j))
    for team in others:
        rest = totals[[t for t in others if t != team]]
        if not len(rest):
            continue
        swap = rosters[team][None] - rosters[me][:, None]
        gain = (win_chances(totals[me] + swap, rest) - win_chances(totals[me], rest)) @ counts
        theirs = (win_chances(totals[team] - swap, rest) - win_chances(totals[team], rest)).sum(-1)
        gain = np.where(theirs >= -ABOUT_EVEN, gain, -np.inf)
        i, j = np.unravel_index(gain.argmax(), gain.shape)
        if gain[i, j] > best[0]:
            best = (float(gain[i, j]), team, int(i), int(j))
    return best


def follow(rosters, free, me, punt=(), moves=MOVES):
    """The league after my best moves under this plan. rosters are players x stats per team."""
    rosters, free, counts = [r.copy() for r in rosters], free.copy(), fights(punt)
    for _ in range(moves):
        gain, team, i, j = best_move(rosters, free, me, counts)
        if gain <= 0:
            break
        other = free if team is None else rosters[team]
        rosters[me][i], other[j] = other[j].copy(), rosters[me][i].copy()
    return rosters


def outcome(rosters, me):
    """Chance in every category in an average week against the rest of the league."""
    totals = np.array([r.sum(axis=0) for r in rosters])
    return win_chances(totals[me], np.delete(totals, me, axis=0))


def candidates(chances):
    """One plan for each of the weakest categories. Nobody gives up what he is winning."""
    return [(CATEGORIES[n],) for n in np.argsort(chances)[:4] if chances[n] < 0.5]
