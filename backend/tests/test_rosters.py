"""Pasted rosters, this week's opponent and the moves suggested against him."""

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest
from app.agent import GMTools
from app.api import create_app
from app.board import board
from app.config import Settings
from app.projections import Projector
from app.rosters import as_text, build_snapshot, read_line, read_rosters, team_id
from app.service import LeagueService
from app.storage import Base, database
from fastapi.testclient import TestClient
from test_projections import NOW, box_scores, league, projector, tools

TABLE = pd.DataFrame(
    {"player": ["Jalen Brunson", "Jalen Williams", "Jaylin Williams", "Nikola Jokic"]},
    index=[1, 2, 3, 4],
)
TEXT = "My team\nJalen Brunson NYK - PG,SG\n\nTheir team\n1. Nikola Jokić DEN - C\n"


def test_lines_from_yahoo_and_plain_names():
    assert read_line("Jalen Brunson NYK - PG,SG") == ("Jalen Brunson", ["PG", "SG"])
    assert read_line("  3. Karl-Anthony Towns Min - PF, C ") == ("Karl-Anthony Towns", ["PF", "C"])
    assert read_line("Shai Gilgeous-Alexander") == ("Shai Gilgeous-Alexander", [])


def test_lines_split_by_a_copied_page_are_joined():
    text = "A\nJalen Brunson\nNYK - PG,SG\nPlayer Note\nJalen Williams\n\nB\nNikola Jokic"
    players = read_rosters(text, TABLE)[0]["players"]
    assert [(p["name"], p["positions"]) for p in players] == [
        ("Jalen Brunson", ["PG", "SG"]),
        ("Jalen Williams", []),
    ]


def test_unclear_names_are_returned_with_suggestions_not_guessed():
    teams = read_rosters("A\nWilliams\nJalen Bronson\n\nB\nNikola Jokic", TABLE)
    unclear, typo = teams[0]["players"]
    assert unclear["espn_id"] is None
    assert set(unclear["suggestions"]) == {"Jalen Williams", "Jaylin Williams"}
    assert typo["espn_id"] is None and typo["suggestions"][0] == "Jalen Brunson"
    assert teams[1]["players"][0]["espn_id"] == 4


@pytest.mark.parametrize(
    "text, problem",
    [
        ("Only\nJalen Brunson", "at least two teams"),
        ("A\nJalen Brunson\n\na\nNikola Jokic", "same name"),
        ("A\n\nJalen Brunson\nNikola Jokic", "has no players"),
    ],
)
def test_text_that_cannot_be_right_is_refused(text, problem):
    with pytest.raises(ValueError, match=problem):
        read_rosters(text, TABLE)


def test_everyone_else_becomes_a_free_agent_and_the_text_round_trips():
    snapshot = build_snapshot(TEXT, TABLE, "210163")
    free = {p.name for p in snapshot.players if p.availability == "free_agent"}
    assert free == {"Jalen Williams", "Jaylin Williams"}
    assert snapshot.players[0].positions == ["PG", "SG"]
    again = build_snapshot(as_text(snapshot), TABLE, "210163", snapshot.effective_at)
    assert again == snapshot


def test_team_ids_survive_an_update():
    assert team_id("Team 8!") == team_id("team 8")
    assert team_id("🏀") != team_id("🔥")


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


def test_roster_endpoints(tmp_path):
    settings = Settings(
        _env_file=None, database_url=f"sqlite:///{tmp_path}/r.db", local_api_token="x" * 40
    )
    engine, sessions = database(settings.database_url)
    Base.metadata.create_all(engine)
    headers = {"Authorization": "Bearer " + settings.local_api_token}
    text = as_text(league())
    with TestClient(create_app(settings, sessions, projector())) as client:

        def send(method, path, **body):
            return client.request(method, "/api/v1" + path, json=body or None, headers=headers)

        assert client.get("/api/v1/rosters").status_code == 401
        assert send("POST", "/rosters/confirm").status_code == 409
        teams = send("POST", "/rosters/check", text=text).json()["teams"]
        assert [t["id"] for t in teams] == ["team-a", "team-b", "team-c"]
        save = {"text": text, "team_id": "team-a", "opponent_id": "team-b"}
        assert send("POST", "/rosters", **save, complete=False).status_code == 422
        assert (
            send("POST", "/rosters", **{**save, "opponent_id": "team-a"}, complete=True).status_code
            == 422
        )
        assert send("GET", "/rosters").json()["text"] == ""  # a refused import changes nothing
        assert send("POST", "/rosters", **save, complete=True).json() == {"saved": 3}
        assert send("GET", "/board").json()["opponent"] == "b"
        assert send("PUT", "/opponent", team_id="team-c").status_code == 200
        assert send("GET", "/board").json()["opponent"] == "c"
        assert send("PUT", "/opponent", team_id="nobody").status_code == 422
        assert send("PUT", "/opponent", team_id=None).status_code == 200

        service = LeagueService(sessions, settings)
        old = build_snapshot(
            text, projector().players(), "210163", datetime.now(timezone.utc) - timedelta(days=3)
        )
        service.import_snapshot("real", old)
        blocked = send("GET", "/board").json()
        assert blocked["status"] == "blocked" and blocked["confirm"] is True
        assert send("POST", "/rosters/confirm").status_code == 200
        assert send("GET", "/board").json()["status"] == "ready"
    with TestClient(
        create_app(settings, sessions, Projector(load=box_scores, ready=lambda: False))
    ) as client:
        reply = client.post("/api/v1/rosters/check", json={"text": text}, headers=headers)
        assert reply.status_code == 409 and "Update NBA data" in reply.json()["detail"]
    engine.dispose()
