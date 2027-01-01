"""Connect imported rosters to projections from real NBA box scores.

Imports say who owns whom. This adds what each player is expected to produce. It never
changes an import, and a player who cannot be identified for certain stays unmatched.
"""

import threading
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from fantasy_gm import data
from fantasy_gm.categories import categories_won
from fantasy_gm.project import project
from fantasy_gm.season import SEASON
from fantasy_gm.trade import simplify

from .schemas import Availability, Snapshot, Stats

HORIZONS = {"week": 7, "month": 28}
GAMES_PER_WEEK = 3.5
MIN_MATCHED = 0.75  # below this share of rostered players, team totals mean little
STALE_DAYS = 3
# Nobody says when an injured player returns. For the season forecast he is back after this.
BACK_AFTER = 28
# What Yahoo says about a player who will not play. GTD and the like stay with the model.
REPORTED_OUT = {"INJ", "O", "OFS", "SUSP", "NA"}
SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}
# Names of the box score columns in an imported Stats object.
NAMES = {"3ptm": "threes", "st": "stl", "to": "turnovers"}


def without_suffix(name):
    words = name.split()
    return " ".join(words[:-1]) if len(words) > 2 and words[-1] in SUFFIXES else name


def link_players(players, table):
    """Map imported player IDs to box score IDs.

    An espn_id settles it. Otherwise the full name has to fit exactly one player on each side.
    """
    exact, loose = {}, {}
    for box_id, name in table["player"].items():
        full = simplify(name)
        exact.setdefault(full, []).append(box_id)
        loose.setdefault(without_suffix(full), []).append(box_id)
    linked, unmatched = {}, {}
    for player in players:
        if player.espn_id is not None:
            if player.espn_id in table.index:
                linked[player.id] = player.espn_id
            else:
                unmatched[player.id] = "No game this season under this espn_id."
            continue
        name = simplify(player.name)
        hits = exact.get(name) or loose.get(without_suffix(name), [])
        if len(hits) == 1:
            linked[player.id] = hits[0]
        else:
            unmatched[player.id] = (
                "Several NBA players fit this name. Add an espn_id."
                if hits
                else "No game this season under this name."
            )
    claims = {}
    for player_id, box_id in linked.items():
        claims.setdefault(box_id, []).append(player_id)
    for owners in claims.values():
        if len(owners) > 1:
            for player_id in owners:
                del linked[player_id]
                unmatched[player_id] = "Another imported player fits the same NBA player."
    return linked, unmatched


def as_stats(row):
    # Projections are weighted sums of valid lines, so rounding is all that could fail validation.
    return Stats.model_construct(**{NAMES.get(s, s): float(row[s]) for s in data.STATS})


def weekly_games(schedule, league, today):
    """Game days of every NBA team in every week of the league from today on."""
    if league is None:
        return []
    found = []
    for week in league.weeks:
        start, end = max(pd.Timestamp(week.start), today), pd.Timestamp(week.end)
        days = schedule[(schedule["date"] >= start) & (schedule["date"] <= end)]
        found.append(days.groupby("team")["date"].agg(list).to_dict())
    return found


def weekly_lines(row, calendar, first_day, today):
    """What a player should produce in every week of the league, as rows in the order of STATS."""
    per_game = np.array([row[f"{s}_pg"] for s in data.STATS], dtype=float)
    if first_day == pd.Timestamp.max:
        first_day = today + pd.Timedelta(days=BACK_AFTER)
    lines = []
    for week in calendar:
        days = week.get(row["team"], [])
        games = len(days) if first_day is None else sum(day >= first_day for day in days)
        lines.append((per_game * row["chance"] * games).tolist())
    return lines


def expected_from(marked, today, last_played):
    """First day the person expects him to play, or None to leave it to the model again."""
    if marked.status == "playing":
        return today
    if marked.back is None:
        return pd.Timestamp.max
    back = pd.Timestamp(marked.back)
    # Once he has played after his return, his own games say more than an old note.
    return None if last_played >= back else back


def with_games(row, games):
    """The same player, certain to play this many games."""
    row = row.copy()
    row["games"], row["chance"] = games, float(games > 0)
    for s in data.STATS:
        row[s] = row[f"{s}_pg"] * games
    return row


class Projector:
    """Keeps the box scores in memory and rereads them only after a download."""

    def __init__(self, load=data.load, ready=data.downloaded, download=data.load):
        self._load, self._ready, self._download = load, ready, download
        self._tables = None
        self._last = (None, None)
        self._projected = (None, None)
        self._lock = threading.Lock()

    def refresh(self):
        with self._lock:
            self._tables = self._download(refresh=True)
            return {"data_through": str(self._tables[0]["date"].max().date())}

    def tables(self):
        with self._lock:
            if self._tables is None and self._ready():
                self._tables = self._load()
            return self._tables

    def players(self):
        """Everybody who has played this season, or None before the first download."""
        tables = self.tables()
        if tables is None:
            return None
        games, _ = tables
        season = games[games["season"] == games["season"].max()].sort_values("date")
        return season.groupby("player_id").agg(player=("player", "last"), team=("team", "last"))

    def _project_all(self, tables, today, days_left):
        """Every NBA player over every horizon. Who owns or marks whom does not change it."""
        key = (id(tables), today)
        if self._projected[0] != key:
            games, schedule = tables
            found = {name: project(games, schedule, today, days) for name, days in HORIZONS.items()}
            found["matchup"] = project(games, schedule, today, days_left)
            found["season"] = project(games, schedule, today, 7, SEASON)
            for table in found.values():
                per_game = table[[f"{s}_pg" for s in data.STATS]].set_axis(list(data.STATS), axis=1)
                table["healthy"] = categories_won(per_game * GAMES_PER_WEEK).to_numpy().tolist()
            # Plain rows: hundreds of players are looked up one by one for every answer.
            self._projected = (
                key,
                {
                    name: (table[["player"]], table.to_dict("index"))
                    for name, table in found.items()
                },
            )
        return self._projected[1]

    def current(self, snapshot, availability):
        """for_snapshot as of now. The board and the league view ask for the same thing in a row."""
        if snapshot is None:
            return self.for_snapshot(None)
        marks = sorted((key, mark.model_dump_json()) for key, mark in availability.items())
        day = datetime.now(ZoneInfo("America/New_York")).date()
        key = (snapshot.model_dump_json(), tuple(marks), day, id(self.tables()))
        if self._last[0] != key:
            self._last = (key, self.for_snapshot(snapshot, availability=availability))
        return self._last[1]

    def for_snapshot(
        self,
        snapshot: Snapshot | None,
        now: datetime | None = None,
        availability: dict[str, Availability] | None = None,
    ) -> dict:
        def unavailable(reason, **more):
            return {"status": "unavailable", "reason": reason, **more}

        if snapshot is None:
            return unavailable("Import the current league snapshot first.")
        if snapshot.mode != "real":
            return unavailable("Fictional players have no NBA games.")
        tables = self.tables()
        if tables is None:
            return unavailable("NBA box scores are not downloaded yet. Use Update NBA data.")
        games, schedule = tables
        # The NBA day ends in the evening in New York, whatever the local date is.
        today = (now or datetime.now(ZoneInfo("UTC"))).astimezone(ZoneInfo("America/New_York"))
        today = pd.Timestamp(today.date())
        through = games["date"].max()
        try:
            # Yahoo's matchups run from Monday to Sunday.
            days_left = 7 - today.weekday()
            found = self._project_all(tables, today, days_left)
            names_table, projected = (
                found["week"][0],
                {name: rows for name, (_, rows) in found.items()},
            )
        except ValueError as exc:
            return unavailable(f"No projection is possible: {exc}.")
        linked, unmatched = link_players(snapshot.players, names_table)
        rostered = [p for p in snapshot.players if p.team_id]
        found = sum(p.id in linked for p in rostered)
        names = {p.id: p.name for p in snapshot.players}
        missing = [
            {
                "id": p.id,
                "name": names[p.id],
                "rostered": bool(p.team_id),
                "reason": unmatched[p.id],
            }
            for p in snapshot.players
            if p.id in unmatched
        ]
        about = {
            "starts": str(today.date()),
            "days_left": days_left,
            "data_through": str(through.date()),
            "stale": bool((today - through).days > STALE_DAYS),
            "matched_rostered": found,
            "rostered": len(rostered),
            "unmatched": missing,
        }
        if not rostered or found < MIN_MATCHED * len(rostered):
            return unavailable(
                "Too few rostered players could be matched to NBA players by name.", **about
            )
        dates = pd.date_range(today, periods=HORIZONS["week"])
        busy = schedule[schedule["date"].isin(dates)].groupby("team")["date"].agg(set)
        monday = today - pd.Timedelta(days=today.weekday())
        played = games[(games["date"] >= monday) & (games["date"] < today)]
        played = played.groupby("player_id")[list(data.STATS)].sum()
        nothing = pd.Series(0.0, index=list(data.STATS))
        people = {p.id: p for p in snapshot.players}
        calendar = weekly_games(schedule, snapshot.league, today)
        windows = {**HORIZONS, "matchup": days_left}
        players = {}
        for player_id, box_id in linked.items():
            week, month = projected["week"][box_id], projected["month"][box_id]
            matchup = projected["matchup"][box_id]
            team_days = busy.get(week["team"], set())
            first_day = None
            marked = (availability or {}).get(player_id)
            reported = people[player_id].reported_status
            if marked is None and reported in REPORTED_OUT:
                first_day = pd.Timestamp.max
            if marked:
                first_day = expected_from(marked, today, week["last_played"])
                if first_day is None:
                    marked = None  # the note is out of date, so it is not shown either
            if first_day is not None:
                # The person's word replaces the chance read from recent games.
                coming = schedule[
                    (schedule["team"] == week["team"]) & (schedule["date"] >= max(today, first_day))
                ]["date"]
                week, month, matchup = (
                    with_games(row, (coming < today + pd.Timedelta(days=windows[name])).sum())
                    for name, row in (("week", week), ("month", month), ("matchup", matchup))
                )
                team_days = {day for day in team_days if day >= first_day}
            players[player_id] = {
                "nba_team": week["team"],
                "reported": reported,
                "marked": marked.model_dump(mode="json") if marked else None,
                "last_played": str(week["last_played"].date()),
                "week": {
                    "games": int(week["games"]),
                    "chance": float(week["chance"]),
                    "days": [day in team_days for day in dates],
                    "stats": as_stats(week),
                },
                "matchup": {
                    "games": int(matchup["games"]),
                    "chance": float(matchup["chance"]),
                    "stats": as_stats(matchup),
                },
                "played": as_stats(played.loc[box_id] if box_id in played.index else nothing),
                "month": {
                    "games": int(month["games"]),
                    "chance": float(month["chance"]),
                    # Weekly average over four weeks, so both horizons read as one week.
                    "stats": as_stats({s: month[s] / 4 for s in data.STATS}),
                },
                "season": weekly_lines(projected["season"][box_id], calendar, first_day, today)
                if snapshot.league
                else None,
                # What he adds per category in a week when healthy, and in total.
                "healthy": week["healthy"],
                "healthy_value": float(sum(week["healthy"])),
            }
        return {"status": "ready", "reason": None, **about, "players": players}


def public(projections: dict) -> dict:
    """Everything except the per-player numbers, for reports and the league overview."""
    return {key: value for key, value in projections.items() if key != "players"}
