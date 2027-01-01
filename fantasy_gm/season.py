"""Play the rest of a head-to-head season many times and count what happens.

Every team starts from its projected line in every week. Real weeks miss those lines in ways
that matter for a table, so the misses are drawn the way they were measured on 2025-26:
categories move together (a team that plays fewer games loses points, rebounds and assists at
once), and part of a miss stays with a team for some weeks (an injury does not end on Sunday).
"""

import math
from dataclasses import dataclass, field

import numpy as np

from .categories import CATEGORIES
from .matchup import ERROR, LEFT
from .project import Params

# How often a player plays weeks from now: a longer look back than for the coming week.
SEASON = Params(half_life=20, prior_games=10, window=20, window_prior=3)
# Measured misses grow by about 10% within ten weeks. Forecasts of whole seasons need more, or
# they trust favourites too much. Chosen by comparing made-up leagues of 2025-26.
FAR = 1.4
LASTING = 0.42  # share of a miss that lasts, and how much of that is left a week later
FADE = 0.93
# Correlation of misses between categories, in the order of CATEGORIES. TO counts as "fewer".
TOGETHER = np.array(
    [
        [1.00, -0.14, 0.18, 0.25, 0.07, 0.03, 0.03, 0.04, -0.01],
        [-0.14, 1.00, 0.08, 0.11, 0.00, 0.08, 0.09, 0.02, -0.07],
        [0.18, 0.08, 1.00, 0.77, 0.47, 0.51, 0.42, 0.24, -0.50],
        [0.25, 0.11, 0.77, 1.00, 0.74, 0.71, 0.57, 0.40, -0.68],
        [0.07, 0.00, 0.47, 0.74, 1.00, 0.65, 0.50, 0.49, -0.62],
        [0.03, 0.08, 0.51, 0.71, 0.65, 1.00, 0.49, 0.34, -0.65],
        [0.03, 0.09, 0.42, 0.57, 0.50, 0.49, 1.00, 0.34, -0.46],
        [0.04, 0.02, 0.24, 0.40, 0.49, 0.34, 0.34, 1.00, -0.33],
        [-0.01, -0.07, -0.50, -0.68, -0.62, -0.65, -0.46, -0.33, 1.00],
    ]
)


@dataclass
class League:
    """lines is weeks x teams x categories, for every week from now to the final."""

    lines: np.ndarray
    pairs: list  # per remaining regular week, the (team, team) matchups
    record: np.ndarray  # teams x (wins, losses, ties) so far
    each_category: bool = True  # every category counts in the table, not only who won the week
    playoff_teams: int = 6
    playoff_weeks: list = field(default_factory=list)  # per round, the weeks it is played over
    reseed: bool = False
    days_left: int = 7  # in the first week, which may have begun


def misses(shape, days_left, rng):
    """How far off every team is, shaped runs x weeks x teams x categories."""
    runs, weeks, teams = shape
    mix = np.linalg.cholesky(TOGETHER)
    size = np.array([ERROR[c] for c in CATEGORIES]) / math.sqrt(2)  # a gap has two teams in it
    draws = rng.standard_normal((2, runs, weeks, teams, len(CATEGORIES))) @ mix.T
    lasting = draws[0]
    for week in range(1, weeks):
        lasting[:, week] = FADE * lasting[:, week - 1] + math.sqrt(1 - FADE**2) * lasting[:, week]
    found = math.sqrt(LASTING) * lasting + math.sqrt(1 - LASTING) * draws[1]
    found *= size * FAR
    found[:, 0] *= LEFT[days_left] / FAR
    return found


def bracket(count):
    """Seeds in the order they meet, best first. Byes are seeds beyond the number of teams."""
    size, order = 2 ** math.ceil(math.log2(count)), [0]
    while len(order) < size:
        order = [x for seed in order for x in (seed, 2 * len(order) - 1 - seed)]
    return order


def play_off(seeds, scores, league):
    """The champion of every run. seeds is runs x playoff teams, scores runs x weeks x teams x 9."""
    runs, count = seeds.shape
    everyone = np.arange(runs)
    order = bracket(count)
    alive = np.tile(order, (runs, 1))  # seed numbers, neighbours meet
    for weeks in league.playoff_weeks:
        if alive.shape[1] == 1:
            break
        if league.reseed:
            alive = np.sort(alive, axis=1)
            alive = np.stack([alive, alive[:, ::-1]], axis=2)[:, : alive.shape[1] // 2]
            alive = alive.reshape(runs, -1)
        a, b = alive[:, ::2], alive[:, 1::2]
        high, low = np.minimum(a, b), np.maximum(a, b)
        winner = np.empty_like(high)
        line = scores[:, weeks].mean(axis=1)
        for game in range(high.shape[1]):
            bye = low[:, game] >= count
            first = seeds[everyone, high[:, game]]
            second = seeds[everyone, np.minimum(low[:, game], count - 1)]
            won = (line[everyone, first] > line[everyone, second]).sum(axis=1)
            upset = (won < len(CATEGORIES) / 2) & ~bye
            winner[:, game] = np.where(upset, low[:, game], high[:, game])
        alive = winner
    return seeds[everyone, alive[:, 0]]


def likely_bracket(order, scores, league):
    """The playoffs if every favourite wins: per round, the games with the favourite's chance."""
    count = league.playoff_teams
    alive, rounds = bracket(count), []
    for weeks in league.playoff_weeks:
        if len(alive) == 1:
            break
        if league.reseed:
            alive = sorted(alive)
            alive = [x for n in range(len(alive) // 2) for x in (alive[n], alive[-1 - n])]
        line, games, left = scores[:, weeks].mean(axis=1), [], []
        for a, b in zip(alive[::2], alive[1::2], strict=True):
            high, low = min(a, b), max(a, b)
            if low >= count:
                games.append({"teams": (int(order[high]), None), "winner": int(order[high])})
                left.append(high)
                continue
            first, second = int(order[high]), int(order[low])
            won = (line[:, first] > line[:, second]).sum(axis=1) > len(CATEGORIES) / 2
            chance = float(won.mean())
            winner = first if chance >= 0.5 else second
            games.append(
                {"teams": (first, second), "winner": winner, "chance": max(chance, 1 - chance)}
            )
            left.append(high if chance >= 0.5 else low)
        rounds.append(games)
        alive = left
    return rounds


def simulate(league, runs=10_000, seed=0, exact=False):
    """Expected table, chances for every team, and this week's matchups.

    exact takes the lines as what happened, without any misses.
    """
    rng = np.random.default_rng(seed)
    weeks, teams, _ = league.lines.shape
    scores = league.lines[None]
    if not exact:
        scores = scores + misses((runs, weeks, teams), league.days_left, rng)
    wins = np.tile(league.record[:, 0] + league.record[:, 2] / 2, (runs, 1)).astype(float)
    played = np.tile(league.record.sum(axis=1), (runs, 1)).astype(float)
    now = []
    for week, pairs in enumerate(league.pairs):
        for i, j in pairs:
            won = (scores[:, week, i] > scores[:, week, j]).sum(axis=1)
            lead = won > len(CATEGORIES) / 2
            points = won if league.each_category else lead.astype(int)
            total = len(CATEGORIES) if league.each_category else 1
            wins[:, i] += points
            wins[:, j] += total - points
            played[:, [i, j]] += total
            if week == 0:
                now.append({"teams": (i, j), "won": won.mean(), "chance": lead.mean()})
    share = wins / np.maximum(played, 1)
    # Ties in the table are broken by chance, which no league does, but it favours nobody.
    table = np.argsort(-(share + rng.random(share.shape) * 1e-9), axis=1)
    place = np.empty_like(table)
    np.put_along_axis(place, table, np.arange(teams)[None], axis=1)
    seeds = table[:, : league.playoff_teams]
    champion = play_off(seeds, scores, league)
    return {
        "wins": wins.mean(axis=0),
        "played": played[0],
        "place": place.mean(axis=0) + 1,
        "playoffs": (place < league.playoff_teams).mean(axis=0),
        "champion": np.bincount(champion, minlength=teams) / runs,
        "now": now,
        "bracket": likely_bracket(np.argsort(place.mean(axis=0)), scores, league),
    }


def round_robin(teams, weeks):
    """A schedule in which everybody meets everybody, for leagues made up in tests."""
    ring, found = list(range(teams)), []
    for _ in range(weeks):
        half = teams // 2
        found.append([(ring[i], ring[-1 - i]) for i in range(half)])
        ring = [ring[0], ring[-1], *ring[1:-1]]
    return found
