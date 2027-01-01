"""Project every player's stats over the coming days.

projection = stats per game x chance that he plays x games his team has

The same function makes today's projections and the ones in the backtest. It drops
everything from the given date onwards first, so a backtest cannot see the future.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .categories import categories_won
from .data import STATS


@dataclass(frozen=True)
class Params:
    half_life: float  # a game this many games ago counts half as much as the latest one
    prior_games: float  # last season's average counts as this many games
    window: int  # team games used to judge whether he is playing
    window_prior: float  # last season's share of games played counts as this many games


# Chosen by backtest.py on 2025-26. Nothing here was tuned on 2026-27.
# Who sat out this week says a lot about next week, but less about the next four.
WEEK = Params(half_life=20, prior_games=10, window=3, window_prior=0)
MONTH = Params(half_life=20, prior_games=10, window=5, window_prior=1)

PRIOR_SHRINK = 10  # a player with few games last season is pulled towards the average player
UNKNOWN_SHARE = 0.5  # share of games played for someone who was not in the league last season
COLUMNS = list(STATS)


def last_season(games):
    """Stats per game and share of games played last season, for everyone who played."""
    by_player = games.groupby("player_id")[COLUMNS]
    total, played = by_player.sum(), by_player.size()
    average_player = total.div(played, axis=0).mean()
    per_game = (total + PRIOR_SHRINK * average_player).div(played + PRIOR_SHRINK, axis=0)
    return per_game, (played / 82).clip(upper=1), average_player


def project(games, schedule, date, days=7, params=None):
    """One row per player who has played this season.

    Stat columns hold projected totals, the same names with _pg hold the projection per game,
    and with _avg the plain season average.
    """
    params = params or (WEEK if days <= 10 else MONTH)
    date = pd.Timestamp(date)
    season = schedule.loc[schedule["date"] >= date, "season"].min()
    if pd.isna(season):
        raise ValueError(f"no games are scheduled on or after {date.date()}")
    now = games[(games["season"] == season) & (games["date"] < date)].sort_values("date")
    if now.empty:
        raise ValueError(f"no games of this season were played before {date.date()}")
    old_per_game, old_share, average_player = last_season(games[games["season"] == season - 1])

    players = now.groupby("player_id").agg(
        player=("player", "last"),
        position=("position", "last"),
        team=("team", "last"),
        played=("date", "size"),
        last_played=("date", "max"),
    )
    average = now.groupby("player_id")[COLUMNS].mean()
    if average_player.isna().any():  # no games from last season at all
        average_player = average.mean()

    # Stats per game: recent games count more, last season fills in while there are few.
    weight = 0.5 ** (now.groupby("player_id").cumcount(ascending=False) / params.half_life)
    weighted = now[COLUMNS].mul(weight, axis=0).groupby(now["player_id"]).sum()
    total = weight.groupby(now["player_id"]).sum()
    prior = old_per_game.reindex(players.index).fillna(average_player)
    per_game = (weighted + params.prior_games * prior).div(total + params.prior_games, axis=0)

    # Chance that he plays: how many of his team's latest games he played.
    team_games = schedule[schedule["season"] == season]
    recent = team_games[team_games["date"] < date].groupby("team").tail(params.window)
    start = recent.groupby("team")["date"].min().reindex(players["team"]).to_numpy()
    length = recent.groupby("team").size().reindex(players["team"]).fillna(0).to_numpy()
    in_window = (
        now["date"].to_numpy()
        >= pd.Series(start, players.index).reindex(now["player_id"]).to_numpy()
    )
    played = pd.Series(in_window, now.index).groupby(now["player_id"]).sum().reindex(players.index)
    share = old_share.reindex(players.index).fillna(UNKNOWN_SHARE)
    players["chance"] = (np.minimum(played, length) + params.window_prior * share) / (
        length + params.window_prior
    )

    coming = team_games[
        (team_games["date"] >= date) & (team_games["date"] < date + pd.Timedelta(days=days))
    ]
    players["games"] = (
        coming.groupby("team").size().reindex(players["team"]).fillna(0).astype(int).to_numpy()
    )
    totals = per_game.mul(players["chance"] * players["games"], axis=0)
    return players.join(totals).join(per_game.add_suffix("_pg")).join(average.add_suffix("_avg"))


def values(players, days, punt=()):
    """Categories per week each player adds, by category and in total, best first."""
    table = categories_won(players, weeks=days / 7).drop(columns=list(punt))
    table["value"] = table.sum(axis=1)
    return table.sort_values("value", ascending=False)
