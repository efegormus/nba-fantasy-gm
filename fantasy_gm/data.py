"""Download box scores and schedules, and turn them into two small tables.

games:    one row per player per regular season game he played, with the stats behind the nine categories
schedule: one row per team per regular season game, played or not
"""

import urllib.request
from pathlib import Path

import pandas as pd

RAW = Path(__file__).parent.parent / "data"
SOURCE = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
SEASON = 2027  # named after the year it ends in: 2027 is 2026-27
REGULAR_SEASON = 2

# Short names for the box score columns behind the nine categories.
STATS = {
    "fgm": "field_goals_made",
    "fga": "field_goals_attempted",
    "ftm": "free_throws_made",
    "fta": "free_throws_attempted",
    "3ptm": "three_point_field_goals_made",
    "pts": "points",
    "reb": "rebounds",
    "ast": "assists",
    "st": "steals",
    "blk": "blocks",
    "to": "turnovers",
}


def files(season):
    return [
        RAW / f"player_box_{season}.parquet",
        RAW / f"nba_schedule_{season}.parquet",
    ]


def downloaded(seasons=(SEASON - 1, SEASON)):
    return all(path.exists() for season in seasons for path in files(season))


def download(season, refresh=False):
    """Fetch the two files of a season. Past seasons never change, so refresh only matters for this one."""
    RAW.mkdir(exist_ok=True)
    paths = []
    for name in (
        f"espn_nba_player_boxscores/player_box_{season}",
        f"espn_nba_schedules/nba_schedule_{season}",
    ):
        path = RAW / (name.split("/")[1] + ".parquet")
        if refresh or not path.exists():
            print("downloading", path.name)
            part = path.with_suffix(".part")  # a broken download never replaces a good file
            urllib.request.urlretrieve(SOURCE + name + ".parquet", part)
            part.replace(path)
        paths.append(path)
    return paths


def clean_games(box, teams):
    """Keep real games of real teams, which drops the All-Star game, and rows where the player got on court."""
    box = box[(box["season_type"] == REGULAR_SEASON) & box["team_abbreviation"].isin(teams)]
    box = box[(box["minutes"] > 0) & box["athlete_id"].notna()]
    return pd.DataFrame(
        {
            "season": box["season"],
            "date": pd.to_datetime(box["game_date"]),
            "player_id": box["athlete_id"].astype(int),
            "player": box["athlete_display_name"],
            "position": box["athlete_position_abbreviation"],
            "team": box["team_abbreviation"],
            "minutes": box["minutes"],
            **{short: box[column] for short, column in STATS.items()},
        }
    ).sort_values(["date", "player_id"], ignore_index=True)


def clean_schedule(raw):
    raw = raw[raw["season_type"] == REGULAR_SEASON]
    sides = [
        pd.DataFrame(
            {
                "season": raw["season"],
                "date": pd.to_datetime(raw["game_date"]),
                "team": raw[f"{side}_abbreviation"],
            }
        )
        for side in ("home", "away")
    ]
    both = pd.concat(sides)
    # An NBA team plays 82 games. All-Star teams and placeholders appear a handful of times.
    counts = both.groupby("team")["date"].transform("size")
    return both[counts > 40].sort_values(["date", "team"], ignore_index=True)


def load(seasons=(SEASON - 1, SEASON), refresh=False):
    games, schedules = [], []
    for season in seasons:
        box_path, schedule_path = download(season, refresh=refresh and season == SEASON)
        schedule = clean_schedule(pd.read_parquet(schedule_path))
        games.append(clean_games(pd.read_parquet(box_path), set(schedule["team"])))
        schedules.append(schedule)
    return pd.concat(games, ignore_index=True), pd.concat(schedules, ignore_index=True)
