"""The website's data and how it is served."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from app.agent import ORDER
from app.api import create_app
from app.board import board
from app.config import Settings
from app.service import LeagueService
from app.storage import Base, database
from fastapi.testclient import TestClient
from test_projections import league, projector, tools


def test_board_matches_the_tools():
    t = tools()
    result = board(t)
    assert result["status"] == "ready" and result["categories"] == ORDER
    assert len(result["roster"]) == 4
    pickup = result["pickups"][0]
    before, after = sum(result["week"]["chance"].values()), sum(pickup["after"]["chance"].values())
    assert after - before == pytest.approx(pickup["gain"], abs=0.002)
    for trade in board(tools(hurt_since=0))["trades"]:
        change = sum(trade["after"]["chance"].values()) - sum(trade["before"]["chance"].values())
        assert change == pytest.approx(trade["gain"], abs=0.002)


def test_days_start_today_and_match_the_number_of_games():
    t = tools()
    result = board(t)
    today = datetime.now(timezone.utc).astimezone(ZoneInfo("America/New_York")).date()
    assert result["days"][0] == str(today) and len(result["days"]) == 7
    for player in result["roster"]:
        assert sum(player["days"]) == t.projections["players"][player["id"]]["week"]["games"]


def test_turnovers_are_shown_as_people_read_them():
    result = board(tools())
    assert result["week"]["you"]["TO"] > 0 and result["week"]["them"]["TO"] > 0


def test_board_says_what_is_missing():
    t = tools()
    t.team_id = None
    assert "Select your own" in board(t)["reason"]
    t = tools()
    t.projected = False
    t.projections = {"status": "unavailable", "reason": "No data yet."}
    assert "No data yet." in board(t)["reason"]


def test_site_is_open_but_its_data_is_not(tmp_path):
    settings = Settings(
        _env_file=None, database_url=f"sqlite:///{tmp_path}/b.db", local_api_token="x" * 40
    )
    engine, sessions = database(settings.database_url)
    Base.metadata.create_all(engine)
    service = LeagueService(sessions, settings)
    service.import_snapshot("real", league())
    setup = service.setup("real")
    setup.managed_team_id = "a"
    service.save_setup("real", setup)
    headers = {"Authorization": "Bearer " + settings.local_api_token}
    with TestClient(create_app(settings, sessions, projector())) as client:
        assert "Coach's board" in client.get("/").text
        assert client.get("/sample.json").json()["sample"] is True
        assert settings.local_api_token not in client.get("/").text
        assert client.get("/api/v1/board").status_code == 401
        assert client.get("/api/v1/board", headers=headers).json()["status"] == "ready"
        own = {**headers, "Origin": "http://testserver"}
        other = {**headers, "Origin": "http://elsewhere.example"}
        assert client.get("/api/v1/board", headers=own).status_code == 200
        assert client.get("/api/v1/board", headers=other).status_code == 403
        assert client.get("/%2e%2e/.env.example").status_code == 404
    engine.dispose()
