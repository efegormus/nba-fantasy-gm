"""Would these projections have helped? Replay whole seasons week by week.

Settings are chosen on 2025-26 and scored on 2026-27, which played no part in choosing them.
"""

import itertools
import json
import math
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

from .categories import (
    AVERAGE,
    CATEGORIES,
    POOL,
    ROSTER,
    SPREAD,
    TEAMS,
    categories_won,
    contributions,
)
from .data import STATS, load
from .matchup import ERROR, LEFT, normal_cdf, lines
from .project import COLUMNS, Params, project
from .season import SEASON, League, round_robin, simulate
from .strategy import candidates, follow, outcome
from .trade import GAP_SLOPE, TRADE_DAYS

RESULTS = Path(__file__).parent.parent / "results" / "backtest.json"
TUNE, TEST = 2026, 2027
LEAGUES = 50  # random leagues drawn per week
REAL = [f"{s}_real" for s in STATS]


def replay(games, schedule, season, params, days=7):
    """Projected and real stats of the rostered players, for every Monday with two weeks of games behind it."""
    dates = games.loc[games["season"] == season, "date"]
    weeks = []
    for monday in pd.date_range(dates.min() + pd.Timedelta(days=14), dates.max(), freq="W-MON"):
        end = monday + pd.Timedelta(days=days)
        if end > dates.max() + pd.Timedelta(days=1):
            break
        table = project(games, schedule, monday, days, params)
        # Who counts as rostered depends on season averages only, so every setting faces the same players.
        best = categories_won(plain(table, "_avg")).sum(axis=1).nlargest(POOL).index
        table = table.loc[best]
        real = games[(games["date"] >= monday) & (games["date"] < end)].groupby("player_id")
        table = table.join(real[COLUMNS].sum().add_suffix("_real")).join(
            real.size().rename("real_games")
        )
        weeks.append(table.fillna({c: 0 for c in [*REAL, "real_games"]}).assign(week=monday))
    return pd.concat(weeks)


def plain(rows, suffix):
    """The stats stored under this suffix, with their plain names."""
    return rows[[f"{s}{suffix}" for s in STATS]].set_axis(COLUMNS, axis=1)


def per_game_error(rows):
    """Mean miss per game, in categories, over periods in which the player played."""
    rows = rows[rows["real_games"] > 0]
    real = plain(rows, "_real").div(rows["real_games"], axis=0)
    return (categories_won(plain(rows, "_pg")) - categories_won(real)).abs().sum(axis=1).mean()


def total_error(rows):
    return (categories_won(rows) - categories_won(plain(rows, "_real"))).abs().sum(axis=1).mean()


def tune(games, schedule):
    """Settings for the coming week and for the coming month.

    Stats per game are settled first, because they do not depend on the window.
    """

    def best(error, options, days=7):
        return min(options, key=lambda p: error(replay(games, schedule, TUNE, p, days)))

    first = best(
        per_game_error,
        [
            Params(h, k, 10, 1)
            for h, k in itertools.product([5, 10, 20, 40, 1000], [1, 2, 5, 10, 20])
        ],
    )
    options = [
        Params(first.half_life, first.prior_games, w, s)
        for w, s in itertools.product([1, 2, 3, 5, 10, 20], [0, 1, 3, 10])
    ]
    return best(total_error, options), best(total_error, options, TRADE_DAYS)


def random_teams(count, rng):
    """Team number of every rostered player, in every league."""
    spots = np.repeat(np.arange(TEAMS), ROSTER)[:count]
    return np.array([rng.permutation(spots) for _ in range(LEAGUES)])


def team_lines(stats, teams):
    """Nine numbers per team, shaped leagues x teams x categories."""
    member = teams[:, None, :] == np.arange(TEAMS)[None, :, None]
    return lines(member @ stats[COLUMNS].to_numpy(dtype=float))


def gaps(rows, seed=0):
    """Projected and real gaps between random teams, one row per pair of teams."""
    rng = np.random.default_rng(seed)
    i, j = np.triu_indices(TEAMS, 1)
    guess, real = [], []
    for _, week in rows.groupby("week"):
        teams = random_teams(len(week), rng)
        for found, stats in ((guess, week[COLUMNS]), (real, plain(week, "_real"))):
            line = team_lines(stats, teams)
            found.append((line[:, i] - line[:, j]).reshape(-1, len(CATEGORIES)))
    return np.concatenate(guess), np.concatenate(real)


def measure_error(rows):
    """Typical miss of the projected gap, by category."""
    guess, real = gaps(rows)
    miss = np.sqrt(np.nanmean((guess - real) ** 2, axis=0))
    return dict(zip(CATEGORIES, miss.tolist(), strict=True))


def score_chances(rows, error):
    """Brier score of the chances (0.25 is a coin toss, lower is better) and how often they held."""
    guess, real = gaps(rows)
    chance = normal_cdf(guess / np.array([error[c] for c in CATEGORIES]))
    decided = ~np.isnan(chance) & (real != 0)
    said, won = chance[decided], (real > 0)[decided]
    sure = np.maximum(said, 1 - said)
    right = (said > 0.5) == won
    table = []
    for low in (0.5, 0.6, 0.7, 0.8, 0.9):
        inside = (sure >= low) & (sure < low + 0.1 if low < 0.9 else True)
        table.append(
            {
                "said": round(float(sure[inside].mean()), 3),
                "right": round(float(right[inside].mean()), 3),
                "categories": int(inside.sum()),
            }
        )
    return {"brier": round(float(((said - won) ** 2).mean()), 4), "calibration": table}


def midweek(games, schedule, season, params):
    """How sure a week gets while it is played: the miss of projected gaps for every day of it.

    Day 0 is Monday morning. Later days add what was already played to a projection of the rest.
    """
    dates = games.loc[games["season"] == season, "date"]
    first, last = dates.min() + pd.Timedelta(days=14), dates.max() - pd.Timedelta(days=6)
    i, j = np.triu_indices(TEAMS, 1)
    table = []
    for day in range(7):
        rng = np.random.default_rng(0)
        guess, real = [], []
        for monday in pd.date_range(first, last, freq="W-MON"):
            now = monday + pd.Timedelta(days=day)
            rows = project(games, schedule, now, 7 - day, params)
            best = categories_won(plain(rows, "_avg")).sum(axis=1).nlargest(POOL).index
            rows = rows.loc[best]
            week = games[
                (games["date"] >= monday) & (games["date"] < monday + pd.Timedelta(days=7))
            ]
            played, whole = (
                part.groupby("player_id")[COLUMNS].sum().reindex(best).fillna(0)
                for part in (week[week["date"] < now], week)
            )
            teams = random_teams(len(best), rng)
            for found, stats in ((guess, played + rows[COLUMNS]), (real, whole)):
                line = team_lines(stats, teams)
                found.append((line[:, i] - line[:, j]).reshape(-1, len(CATEGORIES)))
        guess, real = np.concatenate(guess), np.concatenate(real)
        decided = ~np.isnan(guess) & ~np.isnan(real) & (real != 0)
        miss = np.sqrt(np.nanmean((guess - real) ** 2, axis=0))
        table.append(
            {
                "days_left": 7 - day,
                "miss": miss / np.array([ERROR[c] for c in CATEGORIES]),
                "right": round(float((np.sign(guess) == np.sign(real))[decided].mean()), 3),
            }
        )
    whole_week = table[0]["miss"]
    return [{**row, "miss": round(float((row["miss"] / whole_week).mean()), 3)} for row in table]


def made_up_seasons(games, schedule, season, leagues=40, seed=0):
    """Forecast made-up leagues from the middle of a season, and see who really won.

    Twelve random rosters stay together all season. Their real weeks decide the table and the
    playoffs, so every forecast has an outcome. Real managers change their rosters, which no
    replay can show.
    """
    rng = np.random.default_rng(seed)
    dates = games.loc[games["season"] == season, "date"]
    first = dates.min() + pd.Timedelta(days=(7 - dates.min().weekday()) % 7)
    regular, rounds = 20, 3
    weeks = [first + pd.Timedelta(days=7 * n) for n in range(regular + rounds)]
    all_pairs = round_robin(TEAMS, regular)
    said = {"playoffs": [], "champion": []}
    happened = {"playoffs": [], "champion": []}
    for start in (6, 9, 12, 15):
        table = project(games, schedule, weeks[start], 7, SEASON)
        best = categories_won(plain(table, "_avg")).sum(axis=1).nlargest(POOL).index
        table = table.loc[best]
        per_game = plain(table, "_pg").mul(table["chance"], axis=0)
        guess, real = [], []
        for monday in weeks:
            days = (schedule["date"] >= monday) & (schedule["date"] < monday + pd.Timedelta(days=7))
            count = schedule[days].groupby("team").size()
            guess.append(per_game.mul(table["team"].map(count).fillna(0), axis=0))
            inside = (games["date"] >= monday) & (games["date"] < monday + pd.Timedelta(days=7))
            done = games[inside].groupby("player_id")[COLUMNS].sum()
            real.append(done.reindex(best).fillna(0))
        teams = np.array(
            [rng.permutation(np.repeat(np.arange(TEAMS), ROSTER)) for _ in range(LEAGUES)]
        )
        guess = np.stack([team_lines(g, teams) for g in guess], axis=1)
        real = np.stack([team_lines(r, teams) for r in real], axis=1)
        for n in range(leagues):
            record = np.zeros((TEAMS, 3))
            for week in range(start):
                for i, j in all_pairs[week]:
                    won = np.nansum(real[n, week, i] > real[n, week, j])
                    record[i] += (won, len(CATEGORIES) - won, 0)
                    record[j] += (len(CATEGORIES) - won, won, 0)
            left = len(weeks) - start
            league = League(
                lines=np.nan_to_num(guess[n, start:]),
                pairs=all_pairs[start:],
                record=record,
                playoff_weeks=[[left - rounds + r] for r in range(rounds)],
            )
            forecast = simulate(league, runs=2000, seed=n)
            # The same rules, played once with what really happened.
            league.lines = np.nan_to_num(real[n, start:])
            truth = simulate(league, runs=1, seed=n, exact=True)
            for name in said:
                said[name].append(forecast[name])
                happened[name].append(truth[name])
    result = {"leagues": leagues * 4}
    for name in said:
        p, y = np.concatenate(said[name]), np.concatenate(happened[name])
        edges = [0, 0.02, 0.1, 0.25, 0.5, 0.75, 1.01]
        result[name] = {
            "brier": round(float(((p - y) ** 2).mean()), 4),
            "brier_if_all_teams_were_equal": round(float(y.mean() * (1 - y.mean())), 4),
            "calibration": [
                {
                    "said": round(float(p[k].mean()), 3),
                    "happened": round(float(y[k].mean()), 3),
                    "teams": int(k.sum()),
                }
                for a, b in itertools.pairwise(edges)
                if (k := (p >= a) & (p < b)).any()
            ],
        }
    return result


def giving_up(games, schedule, season, params, leagues=8, weeks=8, seed=1):
    """Would a team win more by giving up a category?

    Twelve random rosters, from four points in the season. Every team makes its best moves once
    with all nine categories in mind and once for every weak category given up. The plan that
    looks best is compared with the balanced one in what both rosters really did afterwards.
    """
    rng = np.random.default_rng(seed)
    dates = games.loc[games["season"] == season, "date"]
    first = dates.min() + pd.Timedelta(days=(7 - dates.min().weekday()) % 7)
    gains = []
    for start in (4, 7, 10, 13):
        now = first + pd.Timedelta(days=7 * start)
        table = project(games, schedule, now, TRADE_DAYS, params)
        value = categories_won(plain(table, "_avg")).sum(axis=1)
        best = value.nlargest(POOL + 60).index  # the last ones are free agents
        line = table.loc[best, COLUMNS].to_numpy(dtype=float) * 7 / TRADE_DAYS
        who = {row.tobytes(): n for n, row in enumerate(line)}
        real = []
        for monday in (now + pd.Timedelta(days=7 * n) for n in range(weeks)):
            inside = (games["date"] >= monday) & (games["date"] < monday + pd.Timedelta(days=7))
            done = games[inside].groupby("player_id")[COLUMNS].sum()
            real.append(done.reindex(best).fillna(0).to_numpy(dtype=float))
        real = np.array(real)

        def won(rosters, me):
            teams = [[who[row.tobytes()] for row in roster] for roster in rosters]
            scored = lines(np.array([real[:, team].sum(axis=1) for team in teams]))
            gap = scored[me] - np.delete(scored, me, axis=0)
            return float(((gap > 0) + 0.5 * (gap == 0)).mean(axis=(0, 1)).sum())

        for _ in range(leagues):
            teams = rng.permutation(POOL).reshape(TEAMS, -1)
            rosters, free = [line[t] for t in teams], line[POOL:]
            for me in range(TEAMS):
                balanced = follow(rosters, free, me)
                plans = [
                    follow(rosters, free, me, punt) for punt in candidates(outcome(rosters, me))
                ]
                if not plans:
                    continue
                other = max(plans, key=lambda plan: outcome(plan, me).sum())
                before, kept, gave = (won(r, me) for r in (rosters, balanced, other))
                gains.append((kept - before, gave - before))
    gains = np.array(gains)
    gap = gains[:, 1] - gains[:, 0]
    return {
        "teams": len(gains),
        "gained_balanced": round(float(gains[:, 0].mean()), 3),
        "gained_giving_one_up": round(float(gains[:, 1].mean()), 3),
        "difference": round(float(gap.mean()), 3),
        "standard_error": round(float(gap.std() / math.sqrt(len(gap))), 3),
    }


def measure_league(rows, seed=0):
    """Average percentages, and how far apart two random teams end up in a week."""
    real = plain(rows, "_real")
    average = {
        "FG%": real["fgm"].sum() / real["fga"].sum(),
        "FT%": real["ftm"].sum() / real["fta"].sum(),
    }
    rng = np.random.default_rng(seed)
    i, j = np.triu_indices(TEAMS, 1)
    gaps = []
    for _, week in rows.groupby("week"):
        teams = random_teams(len(week), rng)
        added = contributions(plain(week, "_real"), average)[CATEGORIES].to_numpy(dtype=float)
        sums = (teams[:, None, :] == np.arange(TEAMS)[None, :, None]) @ added
        gaps.append((sums[:, i] - sums[:, j]).reshape(-1, len(CATEGORIES)))
    spread = np.sqrt((np.concatenate(gaps) ** 2).mean(axis=0))
    return average, dict(zip(CATEGORIES, spread.tolist(), strict=True))


def matchups(rows, versions, seed=0):
    """Share of categories called right between random teams, per version, week and category."""
    rng = np.random.default_rng(seed)
    i, j = np.triu_indices(TEAMS, 1)
    right = {name: [] for name in versions}
    for week, real in rows.groupby("week"):
        teams = random_teams(len(real), rng)
        truth = team_lines(plain(real, "_real"), teams)
        truth = np.sign(truth[:, i] - truth[:, j])
        for name, stats in versions.items():
            guess = team_lines(stats[rows["week"] == week], teams)
            hit = np.where(truth == 0, np.nan, np.sign(guess[:, i] - guess[:, j]) == truth)
            right[name].append(np.nanmean(hit, axis=(0, 1)))
    return {name: np.array(weeks) for name, weeks in right.items()}


def versions_of(rows):
    """What a manager gets from the season averages on Yahoo's player page, and from this project."""
    average = plain(rows, "_avg").mul(rows["games"], axis=0)
    return {
        "season average": average,
        "season average x chance to play": average.mul(rows["chance"], axis=0),
        "projection": rows[COLUMNS],
    }


def week_bootstrap(gain, rounds=5000, seed=0):
    """95% interval for a mean over weeks, resampling whole weeks."""
    picks = np.random.default_rng(seed).integers(0, len(gain), (rounds, len(gain)))
    return [round(float(v), 4) for v in np.percentile(gain[picks].mean(axis=1), [2.5, 97.5])]


def pairs(rows):
    """Every pair of rostered players in a period: the projected gap, and whether it had the right sign."""
    guess, real = categories_won(rows).sum(axis=1), categories_won(plain(rows, "_real")).sum(axis=1)
    gaps, right = [], []
    for week in rows["week"].unique():
        here = (rows["week"] == week).to_numpy()
        g, r = guess.to_numpy()[here], real.to_numpy()[here]
        i, j = np.triu_indices(len(g), 1)
        gap, truth = g[i] - g[j], r[i] - r[j]
        keep = (gap != 0) & (truth != 0)
        gaps.append(np.abs(gap[keep]))
        right.append((gap * truth)[keep] > 0)
    return np.concatenate(gaps) * 7 / TRADE_DAYS, np.concatenate(right)


def fit_slope(gap, right):
    """Logistic curve through 50% at a gap of zero, fitted with Newton's method."""
    slope = 0.0
    for _ in range(50):
        p = 1 / (1 + np.exp(-slope * gap))
        step = np.sum(gap * (right - p)) / np.sum(gap**2 * p * (1 - p))
        slope += step
        if abs(step) < 1e-9:
            break
    return float(slope)


def calibration(gap, right, slope):
    said = 1 / (1 + np.exp(-slope * gap))
    table = []
    for low in (0.5, 0.6, 0.7, 0.8, 0.9):
        inside = (said >= low) & (said < low + 0.1)
        if inside.any():
            means = {"said": said[inside].mean(), "right": right[inside].mean()}
            table.append(
                {name: round(float(v), 3) for name, v in means.items()}
                | {"pairs": int(inside.sum())}
            )
    return table


def run():
    games, schedule = load((TUNE - 1, TUNE, TEST))
    week, month = tune(games, schedule)
    average, spread = measure_league(replay(games, schedule, TUNE, week))
    slope = fit_slope(*pairs(replay(games, schedule, TUNE, month, TRADE_DAYS)))

    rows = replay(games, schedule, TEST, week)
    right = matchups(rows, versions_of(rows))
    gap, sign = pairs(replay(games, schedule, TEST, month, TRADE_DAYS))
    by_week = {name: table.mean(axis=1) for name, table in right.items()}
    mine = by_week["projection"]
    error = measure_error(replay(games, schedule, TUNE, week))
    result = {
        "chosen_on_2025_26": {
            "week": asdict(week),
            "month": asdict(month),
            "gap_slope": round(slope, 3),
            "average": {k: round(v, 4) for k, v in average.items()},
            "spread": {k: round(v, 2) for k, v in spread.items()},
            "matchup_error": {k: float(f"{v:.3g}") for k, v in error.items()},
        },
        "in_the_code": {
            "average": AVERAGE,
            "spread": SPREAD,
            "gap_slope": GAP_SLOPE,
            "matchup_error": ERROR,
            "left": {str(days): share for days, share in LEFT.items()},
        },
        "test_weeks": int(rows["week"].nunique()),
        "test_until": str(games["date"].max().date()),
        "categories_called_right": {name: round(float(v.mean()), 4) for name, v in by_week.items()},
        "gain_95_interval": {
            name: week_bootstrap(mine - v) for name, v in by_week.items() if name != "projection"
        },
        "by_category": {
            name: dict(zip(CATEGORIES, table.mean(axis=0).round(3).tolist(), strict=True))
            for name, table in right.items()
        },
        "win_chances": score_chances(rows, error),
        "during_the_week": {
            "2025_26": midweek(games, schedule, TUNE, week),
            "2026_27": midweek(games, schedule, TEST, week),
        },
        "made_up_seasons": {
            "2025_26": made_up_seasons(games, schedule, TUNE),
            "2024_25": made_up_seasons(*load((TUNE - 2, TUNE - 1)), TUNE - 1),
        },
        "giving_up_a_category": {
            "2025_26": giving_up(games, schedule, TUNE, month),
            "2024_25": giving_up(*load((TUNE - 2, TUNE - 1)), TUNE - 1, month),
        },
        "four_week_pairs_right": round(float(sign.mean()), 3),
        "calibration": calibration(gap, sign, slope),
    }
    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text(json.dumps(result, indent=2) + "\n")
    return result
