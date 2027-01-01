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

from .data import load
from .project import Params, project
from .trade import TRADE_DAYS

RESULTS = Path(__file__).parent.parent / "results" / "backtest.json"
RELEVANT = 150  # players worth a roster spot, by season average so far
TUNE, TEST = 2026, 2027


def mondays(games, season):
    """Every Monday with two weeks of games behind it and a full week of results after it."""
    dates = games.loc[games["season"] == season, "date"]
    first, last = dates.min() + pd.Timedelta(days=14), dates.max() - pd.Timedelta(days=6)
    return pd.date_range(first, last, freq="W-MON")


def replay(games, schedule, season, params, days=7):
    """Projected and real points of the relevant players, for every Monday."""
    weeks = []
    for monday in mondays(games, season):
        end = monday + pd.Timedelta(days=days)
        if end > games.loc[games["season"] == season, "date"].max() + pd.Timedelta(days=1):
            break
        table = project(games, schedule, monday, days, params)
        # The choice of players does not depend on the settings, so every setting faces the same ones.
        table = table.sort_values("average", ascending=False).head(RELEVANT)
        real = games[(games["date"] >= monday) & (games["date"] < end)].groupby("player_id")["fp"].agg(["sum", "size"])
        real = real.reindex(table.index).fillna(0)
        weeks.append(table.assign(week=monday, real=real["sum"], real_games=real["size"]))
    return pd.concat(weeks)


def ppg_error(rows):
    """Mean miss in points per game, over weeks in which the player played."""
    rows = rows[rows["real_games"] > 0]
    return (rows["ppg"] - rows["real"] / rows["real_games"]).abs().mean()


def total_error(rows):
    return (rows["total"] - rows["real"]).abs().mean()


def tune(games, schedule):
    """Settings for the coming week and for the coming month.

    Points per game is settled first, because it does not depend on the window.
    """
    def best(error, options, days=7):
        return min(options, key=lambda p: error(replay(games, schedule, TUNE, p, days)))
    ppg = best(ppg_error, [Params(h, k, 10, 1) for h, k in itertools.product([5, 10, 20, 40, 1000], [1, 2, 5, 10, 20])])
    options = [Params(ppg.half_life, ppg.prior_games, w, s) for w, s in itertools.product([1, 2, 3, 5, 10, 20, 40], [0, 1, 3, 10])]
    return best(total_error, options), best(total_error, options, TRADE_DAYS)


def baselines(rows):
    """What a manager gets from the season average shown on every fantasy site."""
    average = rows.assign(ppg=rows["average"], total=rows["average"] * rows["games"])
    return {
        "season average": average,
        "season average x chance to play": average.assign(total=average["total"] * rows["chance"]),
        "projection": rows,
    }


def pairs(rows):
    """Every pair of relevant players in a week: the projected gap, and whether it had the right sign."""
    gaps, right = [], []
    for _, week in rows.groupby("week"):
        i, j = np.triu_indices(len(week), 1)
        gap = week["total"].to_numpy()[i] - week["total"].to_numpy()[j]
        real = week["real"].to_numpy()[i] - week["real"].to_numpy()[j]
        keep = (gap != 0) & (real != 0)
        gaps.append(np.abs(gap[keep]))
        right.append((gap * real)[keep] > 0)
    return np.concatenate(gaps), np.concatenate(right)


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
            table.append({name: round(float(v), 3) for name, v in means.items()} | {"pairs": int(inside.sum())})
    return table


def week_bootstrap(a, b, error, rounds=2000, seed=0):
    """95% interval for how much lower the error of a is than of b, resampling whole weeks."""
    weeks = a["week"].unique()
    gain = np.array([error(b[b["week"] == w]) - error(a[a["week"] == w]) for w in weeks])
    picks = np.random.default_rng(seed).integers(0, len(weeks), (rounds, len(weeks)))
    return [round(float(v), 2) for v in np.percentile(gain[picks].mean(axis=1), [2.5, 97.5])]


def run():
    games, schedule = load((TUNE - 1, TUNE, TEST))
    week, month = tune(games, schedule)
    rows = replay(games, schedule, TEST, week)
    trades = replay(games, schedule, TEST, month, TRADE_DAYS)
    slope = fit_slope(*pairs(replay(games, schedule, TUNE, month, TRADE_DAYS)))
    gap, right = pairs(trades)
    versions = baselines(rows)
    result = {
        "week": asdict(week),
        "month": asdict(month),
        "gap_slope": float(f"{slope:.3g}"),
        "test_weeks": int(rows["week"].nunique()),
        "test_until": str(games["date"].max().date()),
        "player_weeks": len(rows),
        "errors": {
            name: {"points_per_game": round(float(ppg_error(v)), 2), "weekly_total": round(float(total_error(v)), 2)}
            for name, v in versions.items()
        },
        "gain_95_interval": {
            "points_per_game": week_bootstrap(rows, versions["season average"], ppg_error),
            "weekly_total": week_bootstrap(rows, versions["season average"], total_error),
            "weekly_total_from_ppg_alone": week_bootstrap(rows, versions["season average x chance to play"], total_error),
        },
        "four_week_total": {name: round(float(total_error(v)), 1) for name, v in baselines(trades).items()},
        "four_week_starts": int(trades["week"].nunique()),
        "pairs_right": round(float(right.mean()), 3),
        "calibration": calibration(gap, right, slope),
    }
    assert not math.isnan(slope)
    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text(json.dumps(result, indent=2) + "\n")
    return result
