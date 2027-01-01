"""Project every player's fantasy points over the coming days.

projection = points per game x chance that he plays x games his team has

The same function makes today's projections and the ones in the backtest. It drops
everything from the given date onwards first, so a backtest cannot see the future.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Params:
    half_life: float  # a game this many games ago counts half as much as the latest one
    prior_games: float  # last season's average counts as this many games
    window: int  # team games used to judge whether he is playing
    window_prior: float  # last season's share of games played counts as this many games


# Chosen by backtest.py on 2025-26. Nothing here was tuned on 2026-27.
# Who sat out this week says a lot about next week, but less about the next four.
WEEK = Params(half_life=10, prior_games=2, window=3, window_prior=0)
MONTH = Params(half_life=10, prior_games=2, window=5, window_prior=1)


PRIOR_SHRINK = 10  # a player with few games last season is pulled towards the average player
UNKNOWN_SHARE = 0.5  # share of games played for someone who was not in the league last season


def last_season(games):
    """Points per game and share of games played last season, for everyone who played."""
    by_player = games.groupby("player_id")["fp"].agg(["sum", "size"])
    average_player = (by_player["sum"] / by_player["size"]).mean()
    ppg = (by_player["sum"] + PRIOR_SHRINK * average_player) / (by_player["size"] + PRIOR_SHRINK)
    return ppg, (by_player["size"] / 82).clip(upper=1), average_player


def project(games, schedule, date, days=7, params=None):
    """One row per player who has played this season, best first."""
    params = params or (WEEK if days <= 10 else MONTH)
    date = pd.Timestamp(date)
    season = schedule.loc[schedule["date"] >= date, "season"].min()
    if pd.isna(season):
        raise ValueError(f"no games are scheduled on or after {date.date()}")
    now = games[(games["season"] == season) & (games["date"] < date)].sort_values("date")
    old_ppg, old_share, average_player = last_season(games[games["season"] == season - 1])

    players = now.groupby("player_id").agg(
        player=("player", "last"), position=("position", "last"), team=("team", "last"),
        played=("fp", "size"), average=("fp", "mean"), last_played=("date", "max"),
    )

    if pd.isna(average_player):  # no games from last season at all
        average_player = players["average"].mean()

    # Points per game: recent games count more, last season fills in while there are few.
    games_ago = now.groupby("player_id").cumcount(ascending=False)
    weight = 0.5 ** (games_ago / params.half_life)
    weighted = (weight * now["fp"]).groupby(now["player_id"]).sum()
    total = weight.groupby(now["player_id"]).sum()
    prior = old_ppg.reindex(players.index).fillna(average_player)
    players["ppg"] = (weighted + params.prior_games * prior) / (total + params.prior_games)

    # Chance that he plays: how many of his team's latest games he played.
    team_games = schedule[schedule["season"] == season]
    recent = team_games[team_games["date"] < date].groupby("team").tail(params.window)
    start = recent.groupby("team")["date"].min().reindex(players["team"]).to_numpy()
    length = recent.groupby("team").size().reindex(players["team"]).fillna(0).to_numpy()
    in_window = now["date"].to_numpy() >= pd.Series(start, players.index).reindex(now["player_id"]).to_numpy()
    played = pd.Series(in_window, now.index).groupby(now["player_id"]).sum().reindex(players.index)
    share = old_share.reindex(players.index).fillna(UNKNOWN_SHARE)
    players["chance"] = ((np.minimum(played, length) + params.window_prior * share) / (length + params.window_prior))

    coming = team_games[(team_games["date"] >= date) & (team_games["date"] < date + pd.Timedelta(days=days))]
    players["games"] = coming.groupby("team").size().reindex(players["team"]).fillna(0).astype(int).to_numpy()
    players["total"] = players["ppg"] * players["chance"] * players["games"]
    return players.sort_values("total", ascending=False)
