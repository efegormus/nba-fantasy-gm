"""Turn box score stats into the thing that wins a 9-category league: categories.

A player's value is the number of categories per week he adds to an average team,
compared with a player who contributes nothing. In an even matchup, adding d to a category
whose weekly difference between two teams has standard deviation s raises the chance of
winning it by about d / (s * sqrt(2 * pi)).

Shooting percentages need one more step. What counts is not a player's percentage but
how many more shots he makes than an average shooter would from the same attempts.
"""

import math

import pandas as pd

CATEGORIES = ["FG%", "FT%", "3PTM", "PTS", "REB", "AST", "ST", "BLK", "TO"]
TEAMS, ROSTER = 12, 13  # change these to match your league
POOL = TEAMS * ROSTER

# Measured by backtest.py on 2025-26: average percentages of rostered players, and the
# standard deviation of the weekly difference between two random teams, in each category.
AVERAGE = {"FG%": 0.483, "FT%": 0.799}
SPREAD = {
    "FG%": 15.6,
    "FT%": 7.4,
    "3PTM": 21.5,
    "PTS": 149.4,
    "REB": 55.1,
    "AST": 42.5,
    "ST": 11.5,
    "BLK": 10.6,
    "TO": 19.9,
}


def contributions(stats, average=None):
    """One column per category, in units that can be added up over a roster. More is always better."""
    average = average or AVERAGE
    columns = {
        "FG%": stats["fgm"] - average["FG%"] * stats["fga"],
        "FT%": stats["ftm"] - average["FT%"] * stats["fta"],
        "3PTM": stats["3ptm"],
        "PTS": stats["pts"],
        "REB": stats["reb"],
        "AST": stats["ast"],
        "ST": stats["st"],
        "BLK": stats["blk"],
        "TO": -stats["to"],
    }
    return pd.DataFrame(columns, index=stats.index)


def categories_won(stats, weeks=1.0, spread=None):
    """Categories per week added by stats that were collected over this many weeks."""
    spread = pd.Series(spread or SPREAD)
    return contributions(stats)[CATEGORIES] / weeks / (spread * math.sqrt(2 * math.pi))
