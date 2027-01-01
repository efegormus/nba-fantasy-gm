"""Projections on a made-up NBA, connected to an imported league."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pandas as pd
import pytest
from app.agent import GMTools, run_workflow
from app.api import create_app
from app.config import Settings
from app.demo import demo_snapshot
from app.projections import Projector, link_players
from app.schemas import LeagueSetup, Player, Snapshot
from app.service import LeagueService
from app.storage import Base, database
from fantasy_gm.data import STATS
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

NOW = datetime.now(timezone.utc)
#         fgm fga ftm fta 3ptm pts reb ast st blk to
GUARD = [6, 14, 4, 5, 3, 19, 3, 7, 1.5, 0.2, 3]
BIG = [6, 10, 2, 4, 0, 14, 10, 2, 0.7, 1.6, 1.5]
BENCH = [1, 3, 0, 1, 0, 2, 2, 1, 0.3, 0.2, 1]
STAR = [11, 20, 7, 8, 3, 32, 9, 8, 1.5, 1, 3]
# Team a has guards and a hurt star, team b has bigs, team c has some of each.
LEAGUE = {
    "a": [("Guard One", GUARD), ("Guard Two", GUARD), ("Hurt Star", STAR), ("Bench Guy", BENCH)],
    "b": [("Big One", BIG), ("Big Two", BIG), ("Big Three", BIG), ("Guard Three", GUARD)],
    "c": [("Guard Four", GUARD), ("Big Four", BIG), ("Guard Five", GUARD), ("Big Five", BIG)],
    None: [("Free Big", BIG), ("Free Bench", BENCH)],
}


def box_scores(hurt_since=10):
    """Every player has his own NBA team, which plays every other day."""
    start = pd.Timestamp(NOW.date()) - pd.Timedelta(days=60)
    days = pd.date_range(start, periods=60, freq="2D")
    schedule, games = [], []
    for number, (name, line) in enumerate([p for team in LEAGUE.values() for p in team], 1):
        for day in days:
            schedule.append((2027, day, f"N{number}"))
            sat = name == "Hurt Star" and (pd.Timestamp(NOW.date()) - day).days < hurt_since
            if not sat:
                games.append((2027, day, number, name, "G", f"N{number}", 30, *line))
    columns = ["season", "date", "player_id", "player", "position", "team", "minutes", *STATS]
    return pd.DataFrame(games, columns=columns), pd.DataFrame(
        schedule, columns=["season", "date", "team"]
    )


def league(**changes):
    players = [
        {
            "id": name.lower().replace(" ", "-"),
            "name": name,
            "positions": ["PG" if "Guard" in name else "C"],
            "team_id": team,
            "availability": "rostered" if team else "free_agent",
        }
        for team, roster in LEAGUE.items()
        for name, _ in roster
    ]
    return Snapshot(
        **{
            "mode": "real",
            "league_id": "210163",
            "source": "manual",
            "effective_at": NOW,
            "teams": [{"id": t, "name": t} for t in "abc"],
            "players": players,
            **changes,
        }
    )


def projector(**options):
    return Projector(load=lambda: box_scores(**options), ready=lambda: True)


def tools(snapshot=None, **options):
    snapshot = snapshot or league()
    setup = LeagueSetup(
        league_url="https://basketball.fantasysports.yahoo.com/nba/210163", managed_team_id="a"
    )
    status = {
        "mode": "real",
        "league_id": "210163",
        "freshness": "FRESH",
        "setup": setup.model_dump(),
        "last_successful_refresh": None,
        "data_effective_at": None,
        "team_count": 3,
    }
    return GMTools(status, snapshot, projector(**options).for_snapshot(snapshot))


def player(name, **more):
    return Player(id=more.pop("id", name), name=name, availability="free_agent", **more)


def test_names_link_only_when_they_are_certain():
    table = pd.DataFrame(
        {
            "player": [
                "Luka Dončić",
                "Jaren Jackson Jr.",
                "Sam Same",
                "Sam Same",
                "Tim Hardaway Jr.",
            ]
        },
        index=[1, 2, 3, 4, 5],
    )
    linked, unmatched = link_players(
        [
            player("Luka Doncic"),
            player("Jaren Jackson"),
            player("Sam Same"),
            player("Sam Same", id="settled", espn_id=4),
            player("Luka Donic"),
            player("Somebody", espn_id=99),
        ],
        table,
    )
    assert linked == {"Luka Doncic": 1, "Jaren Jackson": 2, "settled": 4}
    assert "Several" in unmatched["Sam Same"]
    assert set(unmatched) == {"Sam Same", "Luka Donic", "Somebody"}


def test_two_imported_players_cannot_share_one_nba_player():
    table = pd.DataFrame({"player": ["Jaren Jackson Jr."]}, index=[2])
    linked, unmatched = link_players([player("Jaren Jackson"), player("Jaren Jackson Jr.")], table)
    assert linked == {}
    assert len(unmatched) == 2


def test_moves_need_no_imported_statistics():
    waiver = tools().waiver_scout()
    assert waiver["status"] == "evaluated" and waiver["basis"] == "projection"
    best = waiver["candidates"][0]
    assert (best["add_name"], best["drop_name"]) == ("Free Big", "Bench Guy")
    assert best["category_gain"] == pytest.approx(
        sum(best["win_chance_changes"].values()), abs=0.01
    )
    assert best["win_chance_changes"]["REB"] > 0


def test_an_injured_star_is_not_offered_as_a_drop():
    waiver = tools().waiver_scout()
    assert waiver["held_injured"] == ["Hurt Star"]
    assert all(c["drop_name"] != "Hurt Star" for c in waiver["candidates"])


def test_trades_name_what_they_cost_the_partner():
    result = tools(hurt_since=0).trade_analyzer()
    assert result["pairs_examined"] == 32
    assert result["candidates"]
    for c in result["candidates"]:
        assert c["your_category_gain"] > 0
        assert c["partner_category_gain"] >= -0.05
        assert (c["fairness"] == "helps both") == (c["partner_category_gain"] >= 0)


def test_the_projection_uses_nothing_after_today():
    games, schedule = box_scores()
    ahead = games.copy()
    ahead.loc[ahead["date"] > pd.Timestamp(NOW.date()), list(STATS)] = 50
    first, second = (
        Projector(load=lambda g=g: (g, schedule), ready=lambda: True).for_snapshot(league(), NOW)
        for g in (games, ahead)
    )
    assert first["players"] == second["players"]


def test_projections_say_why_they_are_missing():
    empty = Projector(load=box_scores, ready=lambda: False)
    assert "Update NBA data" in empty.for_snapshot(league())["reason"]
    assert empty.for_snapshot(demo_snapshot())["status"] == "unavailable"
    strangers = [p.model_copy(update={"name": "X " + p.name}) for p in league().players]
    assert "Too few" in projector().for_snapshot(league(players=strangers))["reason"]
    late = projector().for_snapshot(league(), NOW + timedelta(days=400))
    assert late["status"] == "unavailable"


def test_without_projections_the_block_explains_both_ways_out():
    t = tools()
    blocked = GMTools(t.status, t.snapshot, {"status": "unavailable", "reason": "No data yet."})
    reason = blocked.waiver_scout()["reason"]
    assert "stats_horizon" in reason and "No data yet." in reason


def test_report_is_serializable_and_keeps_its_sources():
    report = run_workflow(tools(), Settings(_env_file=None), "Review")
    httpx.Request("POST", "http://x", json=report)
    about = report["observations"]["inspect_league"]["projections"]
    assert about["status"] == "ready" and about["data_through"]
    assert "players" not in about


def test_api_and_dashboard(monkeypatch, tmp_path):
    settings = Settings(
        _env_file=None, database_url=f"sqlite:///{tmp_path}/p.db", local_api_token="x" * 40
    )
    engine, sessions = database(settings.database_url)
    Base.metadata.create_all(engine)
    service = LeagueService(sessions, settings)
    service.import_snapshot("real", league())
    setup = service.setup("real")
    setup.managed_team_id = "a"
    service.save_setup("real", setup)
    source = Projector(load=box_scores, ready=lambda: True, download=lambda refresh: box_scores())
    headers = {"Authorization": "Bearer " + settings.local_api_token}
    with TestClient(create_app(settings, sessions, source)) as client:
        assert client.get("/api/v1/projections").status_code == 401
        assert client.post("/api/v1/projections/refresh").status_code == 401
        body = client.get("/api/v1/projections", headers=headers).json()
        assert [row["name"] for row in body["roster"]][-1] in ("Bench Guy", "Hurt Star")

        def offline(refresh):
            raise OSError("no network")

        source._download = offline
        assert client.post("/api/v1/projections/refresh", headers=headers).status_code == 502
        source._download = lambda refresh: box_scores()

        def request(method, url, **kwargs):
            return client.request(
                method,
                url.split("8000", 1)[1],
                params=kwargs["params"],
                json=kwargs.get("json"),
                headers=headers,
            )

        monkeypatch.setattr(httpx, "request", request)
        app = AppTest.from_file(
            str(Path(__file__).parents[2] / "dashboard/main.py"), default_timeout=30
        ).run()
        app.sidebar.radio[1].set_value("My Team").run()
        app.button[0].click().run()
        assert not app.exception and app.success
        app.sidebar.radio[1].set_value("GM Workspace").run()
        app.button[0].click().run()
        assert not app.exception
        assert any("Free Big" in text.value for text in app.text)
    engine.dispose()
