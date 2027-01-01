"""Players the person marked as out or playing."""

from datetime import date, datetime, timedelta, timezone

import pytest
from app.agent import GMTools
from app.api import create_app
from app.board import board
from app.config import Settings
from app.schemas import Availability
from app.storage import Base, database
from fastapi.testclient import TestClient
from test_projections import league, projector, tools


def with_marks(now=None, **marks):
    marks = {k.replace("_", "-"): Availability(**v) for k, v in marks.items()}
    return projector().for_snapshot(league(), now, marks)["players"]


def test_out_means_no_games_anywhere():
    star = with_marks(guard_one={"status": "out"})["guard-one"]
    for horizon in ("week", "month", "matchup"):
        assert star[horizon]["games"] == 0 and star[horizon]["chance"] == 0
        assert star[horizon]["stats"].pts == 0
    assert not any(star["week"]["days"])
    assert star["healthy_value"] == with_marks()["guard-one"]["healthy_value"]


def test_games_count_from_the_return_date():
    today = datetime.now(timezone.utc)
    back = date.today() + timedelta(days=4)
    star = with_marks(today, hurt_star={"status": "out", "back": back})["hurt-star"]
    free = with_marks(today, hurt_star={"status": "playing"})["hurt-star"]
    assert not any(star["week"]["days"][:3])
    assert 0 < star["week"]["games"] < free["week"]["games"]
    assert sum(star["week"]["days"]) == star["week"]["games"]
    assert star["week"]["chance"] == 1


def test_playing_overrides_a_low_chance():
    assert with_marks()["hurt-star"]["week"]["chance"] == 0
    star = with_marks(hurt_star={"status": "playing"})["hurt-star"]
    assert star["week"]["chance"] == 1 and star["week"]["stats"].pts > 60


def test_an_old_note_gives_way_to_games_he_has_played():
    back = date.today() - timedelta(days=20)
    marked = with_marks(guard_one={"status": "out", "back": back})["guard-one"]["week"]
    assert marked == with_marks()["guard-one"]["week"]
    assert with_marks(guard_one={"status": "out", "back": back})["guard-one"]["marked"] is None


def test_a_free_agent_who_is_out_is_not_suggested():
    t = tools()
    marks = {"free-big": Availability(status="out")}
    t = GMTools(t.status, t.snapshot, projector().for_snapshot(league(), availability=marks))
    assert all(p["joins"]["name"] != "Free Big" for p in board(t)["pickups"])


def test_nobody_who_sits_out_is_suggested_even_if_the_drop_alone_helps():
    # Dropping a player with many turnovers can help by itself. That is no reason to add
    # somebody who does not play.
    t = tools()
    marks = {name: Availability(status="out") for name in ("free-big", "free-bench")}
    t = GMTools(t.status, t.snapshot, projector().for_snapshot(league(), availability=marks))
    assert t.waiver_scout()["candidates"] == []


def test_playing_takes_no_date():
    with pytest.raises(ValueError):
        Availability(status="playing", back=date.today())


def test_marks_are_saved_per_player_and_survive_a_roster_update(tmp_path):
    settings = Settings(
        _env_file=None, database_url=f"sqlite:///{tmp_path}/a.db", local_api_token="x" * 40
    )
    engine, sessions = database(settings.database_url)
    Base.metadata.create_all(engine)
    headers = {"Authorization": "Bearer " + settings.local_api_token}
    save = {"mine": [1, 2, 3, 4], "theirs": [5, 6, 7, 8]}
    with TestClient(create_app(settings, sessions, projector())) as client:

        def send(method, path, **body):
            return client.request(method, "/api/v1" + path, json=body or None, headers=headers)

        def find(name):
            shown = send("GET", "/board").json()
            people = shown["roster"] + shown["opponent_roster"]
            return next(p for p in people if p["name"] == name)

        assert send("PUT", "/availability", player_id="espn-5", mark=None).status_code == 422
        send("POST", "/matchup", **save)
        before = send("GET", "/board").json()["week"]["chance"]
        big = find("Big One")  # the opponent's players count too
        assert send("PUT", "/availability", player_id=big["id"], mark={"status": "out"}).is_success
        assert find("Big One")["marked"] == {"status": "out", "back": None}
        assert send("GET", "/board").json()["week"]["chance"]["REB"] >= before["REB"]
        until = {"status": "out", "back": str(date.today() + timedelta(days=3))}
        assert send("PUT", "/availability", player_id=big["id"], mark=until).is_success
        send("POST", "/matchup", **save)
        assert find("Big One")["marked"] == until
        assert send("POST", "/agent/run").status_code == 422  # a question is needed
        assert send("POST", "/agent/run", question="Review").is_success
        assert send("PUT", "/availability", player_id=big["id"], mark=None).is_success
        assert find("Big One")["marked"] is None
        assert send("GET", "/board").json()["week"]["chance"] == before
        bad = {"status": "gone"}
        assert send("PUT", "/availability", player_id=big["id"], mark=bad).status_code == 422
    engine.dispose()
