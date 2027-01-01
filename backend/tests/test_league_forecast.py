"""The league view: places in every category, the table and the playoffs."""

from datetime import date, timedelta

import pytest
from app.agent import ORDER, GMTools
from app.league import forecast, playoff_rounds, ranks
from app.schemas import LeagueTable
from test_projections import league, projector, tools
from test_yahoo import sign_in, world  # noqa: F401

MONDAY = date.today() - timedelta(days=date.today().weekday() + 7)


def table(**changes):
    """Two regular weeks and a final between the best two of three teams."""
    weeks = [
        {
            "week": n,
            "start": MONDAY + timedelta(days=7 * (n - 9)),
            "end": MONDAY + timedelta(days=7 * (n - 9) + 6),
            "pairs": [("a", "b")] if n < 12 else [],
        }
        for n in (10, 11, 12)
    ]
    settings = {
        "current_week": 10,
        "each_category": True,
        "playoff_teams": 2,
        "playoff_start": 12,
        "weeks": weeks,
        "record": {"a": (40, 41, 0), "b": (45, 36, 0), "c": (42, 39, 0)},
    }
    return LeagueTable(**{**settings, **changes})


def with_table(**changes):
    t, snapshot = tools(), league(league=table(**changes).model_dump())
    return GMTools(t.status, snapshot, projector().for_snapshot(snapshot))


def test_equal_teams_share_a_place():
    assert ranks([5, 7, 5, 1]) == [2, 1, 2, 4]


def test_places_cover_every_team_in_every_category():
    result = forecast(with_table())
    assert result["status"] == "ready" and result["categories"] == ORDER
    for category in ORDER:
        places = sorted(team["places"][category] for team in result["teams"])
        assert places[0] == 1 and len(places) == 3
    big = next(team for team in result["teams"] if team["id"] == "b")
    assert big["places"]["REB"] == 1 and big["places"]["AST"] == 3
    fewest = min(result["teams"], key=lambda team: team["values"]["TO"])
    assert fewest["places"]["TO"] == 1


def test_the_season_ends_with_a_table_and_a_champion():
    season = forecast(with_table())["season"]
    assert [row["place"] for row in season["table"]] == [1, 2, 3]
    assert sum(row["champion"] for row in season["table"]) == pytest.approx(1, abs=0.002)
    assert sum(row["playoffs"] for row in season["table"]) == pytest.approx(2, abs=0.002)
    assert len(season["bracket"]) == 1
    assert season["matchups"][0]["teams"][0]["id"] == "a"
    # c has no matchup in these weeks, so its record stays.
    idle = next(row for row in season["table"] if row["id"] == "c")
    assert (idle["wins"], idle["losses"]) == (42, 39)


def test_without_a_schedule_the_places_remain():
    result = forecast(tools())
    assert result["status"] == "ready" and result["season"] is None and result["why_no_season"]


def test_rounds_split_the_playoff_weeks():
    weeks = [{"week": n, "start": MONDAY, "end": MONDAY} for n in range(10, 16)]
    assert playoff_rounds(table(weeks=weeks, playoff_teams=6, playoff_start=13)) == [[3], [4], [5]]
    assert playoff_rounds(table(weeks=weeks, playoff_teams=4, playoff_start=13)) == [[3], [4, 5]]
    assert playoff_rounds(table(weeks=weeks, playoff_teams=6, playoff_start=14)) is None


def test_schedule_must_name_real_teams():
    with pytest.raises(ValueError, match="Schedule"):
        league(league=table(record={"a": (1, 0, 0)}).model_dump())


def test_yahoo_brings_schedule_and_standings(world):  # noqa: F811
    sign_in(world)
    world("POST", "/yahoo/sync", league_id="777")
    result = world("GET", "/league/forecast").json()
    assert result["status"] == "ready"
    assert result["season"]["week"] == 11
    assert result["season"]["table"][0]["now"][0] in (48, 49, 50)
    assert len(result["season"]["matchups"]) == 1


def test_during_the_playoffs_only_the_places_are_shown(world):  # noqa: F811
    world.fake.playoffs = 11
    sign_in(world)
    world("POST", "/yahoo/sync", league_id="777")
    assert world("GET", "/league/forecast").json()["season"] is None


def test_two_typed_teams_are_not_a_league(world):  # noqa: F811
    world("POST", "/matchup", mine=[1, 2], theirs=[5, 6])
    assert "Yahoo" in world("GET", "/league/forecast").json()["reason"]
