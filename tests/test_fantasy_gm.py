"""Small made-up league, so the tests need no download."""
import numpy as np
import pandas as pd
import pytest

from fantasy_gm.backtest import fit_slope, pairs
from fantasy_gm.data import SCORING, clean_games, clean_schedule, fantasy_points
from fantasy_gm.project import MONTH, WEEK, project
from fantasy_gm.trade import find, weigh

NAMES = {1: "Luka Dončić", 2: "Jalen Williams", 3: "Jaylin Williams", 4: "Day'Ron Sharpe"}
POINTS = {1: 50, 2: 40, 3: 20, 4: 10}


def league(skip=()):
    """Each player has his own team, which plays every other day. skip: (player_id, day) he sat out."""
    days = pd.date_range("2026-10-20", periods=40, freq="2D")
    schedule = pd.DataFrame([(2027, d, f"T{i}") for d in days for i in NAMES], columns=["season", "date", "team"])
    games = pd.DataFrame(
        [(2027, d, i, NAMES[i], "G", f"T{i}", 30, POINTS[i]) for n, d in enumerate(days) for i in NAMES if (i, n) not in skip],
        columns=["season", "date", "player_id", "player", "position", "team", "minutes", "fp"],
    )
    return games, schedule


DATE = "2026-11-29"  # day 20 of the schedule is the first game on or after this date


def test_scoring_matches_a_hand_count():
    box = {stat: 0 for stat in SCORING} | {
        "points": 11, "three_point_field_goals_made": 1, "field_goals_made": 3, "field_goals_attempted": 11,
        "free_throws_made": 4, "free_throws_attempted": 6, "rebounds": 8, "steals": 3, "blocks": 1, "turnovers": 1,
    }
    assert fantasy_points(box) == 11 + 1 + 6 - 11 + 4 - 6 + 8 + 12 + 4 - 2


def test_projection_cannot_see_the_future():
    games, schedule = league()
    changed = games.copy()
    changed.loc[changed["date"] >= DATE, "fp"] = 999
    pd.testing.assert_frame_equal(project(games, schedule, DATE), project(changed, schedule, DATE))


def test_total_counts_only_games_in_the_window():
    games, schedule = league()
    players = project(games, schedule, DATE, days=7)
    expected = schedule[(schedule["team"] == "T1") & schedule["date"].between("2026-11-29", "2026-12-05")]
    assert players.loc[1, "games"] == len(expected)
    assert players.loc[1, "total"] == pytest.approx(players.loc[1, "ppg"] * players.loc[1, "games"])


def test_missed_games_lower_the_chance_to_play():
    games, schedule = league(skip={(1, 19), (1, 18), (1, 17)})
    players = project(games, schedule, DATE)
    assert players.loc[1, "chance"] == 0
    assert players.loc[2, "chance"] == 1


def test_a_short_absence_does_not_erase_a_player_from_a_trade():
    games, schedule = league(skip={(1, 19), (1, 18), (1, 17)})
    assert project(games, schedule, DATE, days=28).loc[1, "chance"] > 0.3
    assert MONTH.window > WEEK.window


def test_recent_games_count_more():
    games, schedule = league()
    hot = games.copy()
    hot.loc[(hot["player_id"] == 4) & (hot["date"] >= "2026-11-20") & (hot["date"] < DATE), "fp"] = 30
    p = project(hot, schedule, DATE).loc[4]
    assert p["ppg"] > p["average"]


def test_last_season_fills_in_early_and_fades():
    games, schedule = league()
    old = games.assign(season=2026, date=games["date"] - pd.Timedelta(days=365), fp=80)
    both = pd.concat([old, games])
    early, late = (project(both, schedule, d).loc[4, "ppg"] for d in ("2026-10-23", DATE))
    assert early > late > POINTS[4]


def test_projecting_after_the_season_says_so():
    games, schedule = league()
    with pytest.raises(ValueError, match="no games"):
        project(games, schedule, "2027-07-01")


def test_names():
    players = project(*league(), DATE)
    assert find(players, "luka doncic")["player"] == "Luka Dončić"
    assert find(players, "Sharpe")["player"] == "Day'Ron Sharpe"
    assert find(players, "DayRon Sharpe")["player"] == "Day'Ron Sharpe"
    with pytest.raises(LookupError, match="Jalen Williams.*Jaylin Williams|Jaylin Williams.*Jalen Williams"):
        find(players, "Williams")
    with pytest.raises(LookupError, match="Did you mean Luka"):
        find(players, "Luka Donic")
    with pytest.raises(LookupError):
        find(players, "")


def test_trade_fills_the_empty_spot_from_free_agency():
    players = project(*league(), DATE, days=28)
    result = weigh(players, ["Jalen Williams", "Sharpe"], ["Doncic"])
    total = players["total"]
    assert result["fillers"] == 1
    assert result["gain"] == pytest.approx(total[1] + result["free_agent"] - total[2] - total[4])
    assert result["confidence"] is None


def test_trade_is_symmetric_and_rejects_the_same_player_twice():
    players = project(*league(), DATE, days=28)
    there, back = weigh(players, ["Doncic"], ["Sharpe"]), weigh(players, ["Sharpe"], ["Doncic"])
    assert there["gain"] == pytest.approx(-back["gain"])
    assert there["confidence"] == back["confidence"] > 0.5
    with pytest.raises(LookupError, match="twice"):
        weigh(players, ["Doncic"], ["Luka Doncic"])


def test_cleaning_drops_all_star_teams_and_players_who_sat():
    dates = pd.date_range("2026-10-20", periods=82)
    raw = pd.DataFrame({"season": 2027, "season_type": 2, "game_date": dates, "home_abbreviation": "NY", "away_abbreviation": "BOS"})
    star = raw.head(1).assign(home_abbreviation="EAST", away_abbreviation="WEST")
    schedule = clean_schedule(pd.concat([raw, star]))
    assert set(schedule["team"]) == {"NY", "BOS"}
    row = {stat: 1.0 for stat in SCORING} | {
        "season": 2027, "season_type": 2, "game_date": "2026-10-20", "athlete_id": 1.0, "athlete_display_name": "A",
        "athlete_position_abbreviation": "G", "team_abbreviation": "NY", "minutes": 20.0,
    }
    box = pd.DataFrame([row, row | {"minutes": np.nan}, row | {"team_abbreviation": "EAST"}, row | {"season_type": 3}])
    assert len(clean_games(box, {"NY", "BOS"})) == 1


def test_slope_recovers_a_known_curve():
    rng = np.random.default_rng(0)
    gap = rng.uniform(0, 300, 50_000)
    right = rng.random(50_000) < 1 / (1 + np.exp(-0.01 * gap))
    assert fit_slope(gap, right) == pytest.approx(0.01, rel=0.05)


def test_pairs_count_a_gap_with_the_wrong_sign_as_wrong():
    rows = pd.DataFrame({"week": 1, "total": [30, 20, 10], "real": [5, 9, 1]})
    gap, right = pairs(rows)
    assert sorted(gap) == [10, 10, 20]
    assert right.tolist() == [False, True, True]
