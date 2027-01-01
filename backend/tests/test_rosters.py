"""This week's two rosters, and the moves suggested against the opponent."""

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest
from app.agent import GMTools
from app.api import create_app
from app.board import board
from app.config import Settings
from app.projections import Projector
from app.rosters import confirmed, two_teams
from app.service import LeagueService
from app.storage import Base, database
from fastapi.testclient import TestClient
from test_projections import NOW, box_scores, league, projector, tools

# Numbers of the made-up players: team a is 1 to 4, team b is 5 to 8, the free agents are 13, 14.
PAIR = {"mine": [1, 2, 3, 4], "theirs": [5, 6, 7, 8]}


@pytest.fixture(autouse=True)
def small_league(monkeypatch):
    monkeypatch.setattr("app.agent.USUALLY_OWNED", 1)  # only Hurt Star in this tiny NBA


@pytest.fixture
def send(tmp_path):
    settings = Settings(
        _env_file=None, database_url=f"sqlite:///{tmp_path}/r.db", local_api_token="x" * 40
    )
    engine, sessions = database(settings.database_url)
    Base.metadata.create_all(engine)
    headers = {"Authorization": "Bearer " + settings.local_api_token}
    with TestClient(create_app(settings, sessions, projector())) as client:

        def call(method, path, **body):
            return client.request(method, "/api/v1" + path, json=body or None, headers=headers)

        call.client, call.service = client, LeagueService(sessions, settings)
        yield call
    engine.dispose()


def test_a_matchup_is_two_teams_and_says_it_is_incomplete():
    table = projector().players()
    snapshot = two_teams([1, 2], [5], table, "210163", ("My team", "Rivals"))
    assert [t.name for t in snapshot.teams] == ["My team", "Rivals"]
    assert snapshot.complete is False
    assert sum(p.availability == "free_agent" for p in snapshot.players) == len(table) - 3


@pytest.mark.parametrize(
    "mine, theirs, problem",
    [
        ([], [5], "both teams"),
        ([1, 5], [5], "one team"),
        ([1, 1], [5], "one team"),
        ([1], [999], "Unknown"),
    ],
)
def test_a_matchup_that_cannot_be_right_is_refused(mine, theirs, problem):
    with pytest.raises(ValueError, match=problem):
        two_teams(mine, theirs, projector().players(), "210163")


def test_entering_a_matchup_fills_the_board(send):
    assert send.client.get("/api/v1/players").status_code == 401
    assert {"id": 1, "name": "Guard One", "team": "N1"} in send("GET", "/players").json()["players"]
    assert send("POST", "/matchup", mine=[1], theirs=[]).status_code == 422
    assert send("POST", "/matchup", **PAIR).is_success
    shown = send("GET", "/board").json()
    assert shown["status"] == "ready" and shown["opponent"] == "Opponent"
    assert shown["complete"] is False and shown["trades"] == []
    assert send("GET", "/rosters").json()["matchup"] == PAIR


def test_a_player_who_is_taken_is_not_suggested_again(send):
    send("POST", "/matchup", **PAIR)
    first = send("GET", "/board").json()["pickups"][0]["joins"]
    assert send("PUT", "/taken", player_id=first["id"]).is_success
    left = [p["joins"]["id"] for p in send("GET", "/board").json()["pickups"]]
    assert first["id"] not in left
    send("POST", "/matchup", **PAIR)  # still known after an update
    assert first["id"] not in [p["joins"]["id"] for p in send("GET", "/board").json()["pickups"]]
    send("PUT", "/taken", player_id=first["id"], taken=False)
    assert send("GET", "/board").json()["pickups"][0]["joins"]["id"] == first["id"]


def test_stars_are_not_taken_for_free_agents_when_other_teams_are_unknown(send):
    send("POST", "/matchup", mine=[1, 2, 4], theirs=PAIR["theirs"])  # nobody entered Hurt Star
    star = next(p["id"] for p in send("GET", "/players").json()["players"] if "Star" in p["name"])
    send("PUT", "/availability", player_id=f"espn-{star}", mark={"status": "playing"})
    joins = [p["joins"]["name"] for p in send("GET", "/board").json()["pickups"]]
    assert joins and "Hurt Star" not in joins


def test_old_players_are_shown_with_their_age_until_confirmed(send):
    assert send("POST", "/rosters/confirm").status_code == 409
    send("POST", "/matchup", **PAIR)
    old = confirmed(
        two_teams(PAIR["mine"], PAIR["theirs"], projector().players(), "210163"),
        datetime.now(timezone.utc) - timedelta(days=3),
    )
    send.service.import_snapshot("real", old)
    shown = send("GET", "/board").json()
    assert shown["status"] == "ready" and shown["old"] is True
    assert send("POST", "/rosters/confirm").is_success
    assert send("GET", "/board").json()["old"] is False


@pytest.mark.parametrize("day, new", [(6, False), (7, False), (8, True)])
def test_an_opponent_is_for_one_week(day, new):
    # Entered on Monday 30 November 2026. The week ends with Sunday 6 December in New York.
    t = against("b")
    t.snapshot.effective_at = datetime(2026, 11, 30, 18, tzinfo=timezone.utc)
    now = datetime(2026, 12, day, 4, tzinfo=timezone.utc)  # the evening before in New York
    assert board(t, now)["new_week"] is new


def test_taken_players_are_named_so_that_it_can_be_undone(send):
    send("POST", "/matchup", **PAIR)
    first = send("GET", "/board").json()["pickups"][0]["joins"]
    send("PUT", "/taken", player_id=first["id"])
    assert send("GET", "/board").json()["taken"] == [{"id": first["id"], "name": first["name"]}]


def test_without_box_scores_the_names_are_missing(send, tmp_path):
    settings = Settings(
        _env_file=None, database_url=f"sqlite:///{tmp_path}/r.db", local_api_token="x" * 40
    )
    _, sessions = database(settings.database_url)
    empty = Projector(load=box_scores, ready=lambda: False)
    with TestClient(create_app(settings, sessions, empty)) as client:
        reply = client.get("/api/v1/players", headers={"Authorization": "Bearer " + "x" * 40})
        assert reply.status_code == 409 and "Update NBA data" in reply.json()["detail"]


def against(opponent, **options):
    t = tools(**options)
    t.status["setup"]["opponent_team_id"] = opponent
    return GMTools(t.status, t.snapshot, t.projections)


def test_moves_are_judged_against_the_opponent():
    t = against("b")
    result = t.waiver_scout()
    assert result["opponent_team_id"] == "b"
    assert result["days_left"] == t.projections["days_left"]
    assert result["win_chances"] != tools().waiver_scout()["win_chances"]
    shown = board(t)
    assert shown["opponent"] == "b"
    for pickup in shown["pickups"]:
        change = sum(pickup["after"]["chance"].values()) - sum(shown["week"]["chance"].values())
        assert change == pytest.approx(pickup["gain"], abs=0.002)


def test_a_dropped_player_keeps_what_he_already_produced():
    games, schedule = box_scores()
    thursday = pd.Timestamp(NOW.date()) - pd.Timedelta(days=NOW.weekday()) + pd.Timedelta(days=3)
    now = datetime(*thursday.timetuple()[:3], 18, tzinfo=timezone.utc)
    source = Projector(load=lambda: (games, schedule), ready=lambda: True)
    t = against("b")
    t = GMTools(t.status, t.snapshot, source.for_snapshot(league(), now))
    monday = thursday - pd.Timedelta(days=3)
    done = games[(games["date"] >= monday) & (games["date"] < thursday)]
    guard = next(p for p in t.snapshot.players if p.name == "Guard One")
    assert t.projections["days_left"] == 4
    assert t.played(guard)[5] == done.loc[done["player"] == "Guard One", "pts"].sum() > 0
    _, rosters, total, _, _ = t.week()
    expected = sum(t.line(p, "matchup") + t.played(p) for p in rosters["a"])
    assert np.allclose(total, expected)


def test_a_good_player_is_not_dropped_for_one_week():
    snapshot = league()
    weak = [p for p in snapshot.players if p.name != "Free Big"]
    t = tools(league(players=[p.model_dump() for p in weak]), hurt_since=0)
    result = t.waiver_scout()
    assert {"Hurt Star", "Guard One", "Guard Two"} == set(result["too_good_to_drop"])
    assert all(c["drop_name"] == "Bench Guy" for c in result["candidates"])
