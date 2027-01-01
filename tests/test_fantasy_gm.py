"""Small made-up league, so the tests need no download."""

import math

import numpy as np
import pandas as pd
import pytest

from fantasy_gm.__main__ import main
from fantasy_gm.backtest import fit_slope, matchups, measure_league, team_lines
from fantasy_gm.categories import AVERAGE, CATEGORIES, SPREAD, categories_won, contributions
from fantasy_gm.data import STATS, clean_games, clean_schedule
from fantasy_gm.matchup import ERROR, win_chances
from fantasy_gm.project import MONTH, WEEK, project, values
from fantasy_gm.trade import find, weigh

NAMES = {1: "Luka Dončić", 2: "Jalen Williams", 3: "Jaylin Williams", 4: "Day'Ron Sharpe"}
#          fgm fga ftm fta 3ptm pts reb ast st blk to
LINES = {
    1: [11, 22, 8, 10, 4, 34, 8, 9, 1, 0, 4],
    2: [8, 16, 5, 6, 1, 22, 5, 5, 2, 1, 2],
    3: [3, 6, 1, 1, 1, 8, 5, 2, 1, 1, 1],
    4: [4, 7, 1, 3, 0, 9, 7, 1, 1, 1, 1],
}
DATE = "2026-11-29"  # every team has played 20 games before this date


def league(skip=()):
    """Each player has his own team, which plays every other day. skip: (player_id, game) he sat out."""
    days = pd.date_range("2026-10-20", periods=40, freq="2D")
    schedule = pd.DataFrame(
        [(2027, d, f"T{i}") for d in days for i in NAMES], columns=["season", "date", "team"]
    )
    games = pd.DataFrame(
        [
            (2027, d, i, NAMES[i], "G", f"T{i}", 30, *LINES[i])
            for n, d in enumerate(days)
            for i in NAMES
            if (i, n) not in skip
        ],
        columns=["season", "date", "player_id", "player", "position", "team", "minutes", *STATS],
    )
    return games, schedule


def stats(**given):
    return pd.DataFrame([{s: 0.0 for s in STATS} | given])


def test_percentages_reward_volume_and_turnovers_count_against():
    few, many = stats(ftm=2, fta=2), stats(ftm=10, fta=10)
    assert contributions(many)["FT%"][0] == pytest.approx(5 * contributions(few)["FT%"][0])
    assert contributions(stats(ftm=AVERAGE["FT%"] * 10, fta=10))["FT%"][0] == pytest.approx(0)
    assert contributions(stats(fgm=2, fga=10))["FG%"][0] < 0
    assert categories_won(stats(to=3))["TO"][0] < 0


def test_value_is_the_change_in_the_chance_to_win_a_category():
    added = 10
    exact = 0.5 * (1 + math.erf(added / SPREAD["REB"] / math.sqrt(2))) - 0.5
    assert categories_won(stats(reb=added))["REB"][0] == pytest.approx(exact, rel=0.02)
    assert categories_won(stats(reb=4 * added), weeks=4)["REB"][0] == pytest.approx(exact, rel=0.02)


def test_projection_cannot_see_the_future():
    games, schedule = league()
    changed = games.copy()
    changed.loc[changed["date"] >= DATE, list(STATS)] = 99
    pd.testing.assert_frame_equal(project(games, schedule, DATE), project(changed, schedule, DATE))


def test_totals_count_only_games_in_the_window():
    games, schedule = league()
    p = project(games, schedule, DATE, days=7).loc[1]
    expected = schedule[
        (schedule["team"] == "T1") & schedule["date"].between("2026-11-29", "2026-12-05")
    ]
    assert p["games"] == len(expected)
    assert p["pts"] == pytest.approx(p["pts_pg"] * p["games"])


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
    def blocks(start, end):
        games, schedule = league()
        games.loc[(games["player_id"] == 4) & games["date"].between(start, end), "blk"] = 5
        return project(games, schedule, DATE).loc[4]

    early, late = blocks("2026-10-20", "2026-10-26"), blocks("2026-11-21", "2026-11-27")
    assert early["blk_avg"] == late["blk_avg"]
    assert early["blk_pg"] < late["blk_pg"]


def test_last_season_fills_in_early_and_fades():
    games, schedule = league()
    old = games.assign(season=2026, date=games["date"] - pd.Timedelta(days=365), pts=40)
    both = pd.concat([old, games])
    early, late = (project(both, schedule, d).loc[4, "pts_pg"] for d in ("2026-10-23", DATE))
    assert early > late > 9


def test_dates_without_games_say_so():
    games, schedule = league()
    with pytest.raises(ValueError, match="no games are scheduled"):
        project(games, schedule, "2027-07-01")
    with pytest.raises(ValueError, match="were played before"):
        project(games, schedule, "2026-10-20")


def test_punting_removes_a_category_from_the_value():
    players = project(*league(), DATE)
    full, punt = values(players, 7), values(players, 7, ["TO"])
    assert "TO" not in punt
    assert punt.loc[1, "value"] == pytest.approx(full.loc[1, "value"] - full.loc[1, "TO"])


def test_names():
    players = project(*league(), DATE)
    assert find(players, "luka doncic")["player"] == "Luka Dončić"
    assert find(players, "Sharpe")["player"] == "Day'Ron Sharpe"
    assert find(players, "DayRon Sharpe")["player"] == "Day'Ron Sharpe"
    with pytest.raises(LookupError, match="could be"):
        find(players, "Williams")
    with pytest.raises(LookupError, match="Did you mean Luka"):
        find(players, "Luka Donic")
    with pytest.raises(LookupError):
        find(players, "")


def test_trade_fills_the_empty_spot_with_somebody_else(monkeypatch):
    monkeypatch.setattr("fantasy_gm.trade.POOL", 0)  # everybody else is a free agent
    players = project(*league(), DATE, days=28)
    result = weigh(players, ["Jalen Williams", "Sharpe"], ["Doncic"])
    table = values(players, 28)
    assert result["fillers"] == 1
    assert result["confidence"] is None
    assert result["gain"] == pytest.approx(result["change"].sum())
    # The only player left over is Jaylin Williams.
    assert result["gain"] == pytest.approx(
        table["value"][1] + table["value"][3] - table["value"][2] - table["value"][4]
    )


def test_trade_is_symmetric_and_rejects_the_same_player_twice():
    players = project(*league(), DATE, days=28)
    there, back = weigh(players, ["Doncic"], ["Sharpe"]), weigh(players, ["Sharpe"], ["Doncic"])
    assert there["gain"] == pytest.approx(-back["gain"])
    assert there["confidence"] == back["confidence"] > 0.5
    with pytest.raises(LookupError, match="twice"):
        weigh(players, ["Doncic"], ["Luka Doncic"])


def test_cleaning_drops_all_star_teams_and_players_who_sat():
    dates = pd.date_range("2026-10-20", periods=82)
    raw = pd.DataFrame(
        {
            "season": 2027,
            "season_type": 2,
            "game_date": dates,
            "home_abbreviation": "NY",
            "away_abbreviation": "BOS",
        }
    )
    star = raw.head(1).assign(home_abbreviation="EAST", away_abbreviation="WEST")
    schedule = clean_schedule(pd.concat([raw, star]))
    assert set(schedule["team"]) == {"NY", "BOS"}
    row = {column: 1.0 for column in STATS.values()} | {
        "season": 2027,
        "season_type": 2,
        "game_date": "2026-10-20",
        "athlete_id": 1.0,
        "athlete_display_name": "A",
        "athlete_position_abbreviation": "G",
        "team_abbreviation": "NY",
        "minutes": 20.0,
    }
    box = pd.DataFrame(
        [
            row,
            row | {"minutes": np.nan},
            row | {"team_abbreviation": "EAST"},
            row | {"season_type": 3},
        ]
    )
    assert len(clean_games(box, {"NY", "BOS"})) == 1


def made_up_weeks():
    rng = np.random.default_rng(1)
    made = pd.DataFrame(rng.poisson(20, (156 * 3, len(STATS))), columns=list(STATS)).astype(float)
    made["fga"] += made["fgm"]
    made["fta"] += made["ftm"]
    return made.join(made.add_suffix("_real")).assign(week=np.repeat([1, 2, 3], 156))


def test_a_perfect_projection_calls_every_category():
    rows = made_up_weeks()
    right = matchups(
        rows,
        {
            "perfect": rows[list(STATS)],
            "noise": rows[list(STATS)].sample(frac=1, random_state=0).set_axis(rows.index),
        },
    )
    assert np.allclose(right["perfect"], 1)
    assert right["noise"].mean() < 0.6


def test_team_percentages_come_from_makes_and_attempts():
    two = pd.concat([stats(fgm=1, fga=1), stats(fgm=0, fga=9)], ignore_index=True)
    teams = np.zeros((50, 2), dtype=int)
    assert team_lines(two, teams)[0, 0, CATEGORIES.index("FG%")] == pytest.approx(0.1)


def test_spread_matches_the_theory_for_independent_players():
    _, spread = measure_league(made_up_weeks())
    assert spread["REB"] == pytest.approx(math.sqrt(2 * 13 * 20), rel=0.1)


def test_slope_recovers_a_known_curve():
    rng = np.random.default_rng(0)
    gap = rng.uniform(0, 2, 50_000)
    right = rng.random(50_000) < 1 / (1 + np.exp(-3 * gap))
    assert fit_slope(gap, right) == pytest.approx(3, rel=0.05)


def test_commands(monkeypatch, capsys):
    monkeypatch.setattr("fantasy_gm.__main__.load", lambda refresh: league())
    assert main(["--date", DATE, "rank", "--punt", "ft%"]) == 0
    assert "FT%" not in capsys.readouterr().out
    assert main(["--date", DATE, "player", "Doncic"]) == 0
    assert "50.0%" in capsys.readouterr().out
    assert main(["--date", DATE, "trade", "--give", "Doncic", "--get", "Sharpe"]) == 0
    assert "lose about" in capsys.readouterr().out
    assert main(["--date", DATE, "player", "Williams"]) == 1


def test_win_chances_follow_the_gap():
    team = np.full(len(STATS), 50.0)
    better = team.copy()
    better[list(STATS).index("reb")] += ERROR["REB"]
    better[list(STATS).index("to")] += ERROR["TO"]
    chances = dict(zip(CATEGORIES, win_chances(better, team[None]), strict=True))
    assert chances["REB"] == pytest.approx(0.841, abs=0.001)
    assert chances["TO"] == pytest.approx(0.159, abs=0.001)
    assert chances["PTS"] == 0.5
    assert win_chances(np.zeros(len(STATS)), team[None])[0] == 0.5  # no attempts on one side
