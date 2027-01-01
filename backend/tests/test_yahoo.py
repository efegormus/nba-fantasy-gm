"""Reading a league with the person's own Yahoo sign-in, against a made-up Yahoo."""

import json
import stat

import pytest
from app.api import create_app
from app.config import Settings
from app.storage import Base, database
from app.yahoo import Yahoo, YahooError
from fake_yahoo import FakeYahoo
from fastapi.testclient import TestClient
from test_projections import LEAGUE, projector

TEAMS = [
    (
        f"Team <{key}>",
        [(name, "PG" if "Guard" in name else "C", None) for name, _ in LEAGUE[key]],
    )
    for key in "abc"
]
TEAMS[1][1][0] = ("Big One", "C,IL", "INJ")
TEAMS[1][1].append(("Somebody Else", "PG", None))


@pytest.fixture
def world(tmp_path):
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path}/y.db",
        local_api_token="x" * 40,
        yahoo_client_id="id",
        yahoo_client_secret="secret",
    )
    engine, sessions = database(settings.database_url)
    Base.metadata.create_all(engine)
    fake = FakeYahoo(TEAMS, league_id="777")
    yahoo = Yahoo(settings, tmp_path / "token.json", fake.client)
    headers = {"Authorization": "Bearer " + settings.local_api_token}
    with TestClient(create_app(settings, sessions, projector(), yahoo)) as client:

        def send(method, path, **body):
            return client.request(method, "/api/v1" + path, json=body or None, headers=headers)

        send.fake, send.yahoo, send.client = fake, yahoo, client
        yield send
    engine.dispose()


def sign_in(send):
    send("POST", "/yahoo/start")
    assert send("POST", "/yahoo/finish", answer="goodcode").is_success


def test_a_private_league_is_read_after_signing_in(world):
    assert world.client.get("/api/v1/yahoo").status_code == 401
    assert world("GET", "/yahoo").json() == {"configured": True, "connected": False}
    assert world("POST", "/yahoo/sync", league_id="777").status_code == 502
    sign_in(world)
    assert world("GET", "/yahoo/leagues").json()["leagues"] == [
        {"id": "777", "name": "Private league"}
    ]
    assert world("POST", "/yahoo/sync", league_id="777").json() == {"saved": 3, "opponent": True}
    shown = world("GET", "/board").json()
    assert shown["status"] == "ready" and shown["source"] == "yahoo" and shown["complete"] is True
    assert shown["team"] == "Team <a>" and shown["opponent"] == "Team <b>"
    assert shown["league_id"] == "777" and shown["unmatched"] == ["Somebody Else"]
    setup = world("GET", "/league").json()["setup"]
    assert setup["rules"]["weekly_acquisition_limit"] == 4
    assert setup["rules"]["roster_slots"]["UTIL"] == 2


def test_players_yahoo_reports_as_injured_do_not_play_unless_i_say_so(world):
    sign_in(world)
    world("POST", "/yahoo/sync", league_id="777")

    def big():
        return next(
            p for p in world("GET", "/board").json()["opponent_roster"] if p["name"] == "Big One"
        )

    assert big()["reported"] == "INJ" and big()["chance"] == 0
    world("PUT", "/availability", player_id=big()["id"], mark={"status": "playing"})
    assert big()["chance"] == 1


def test_the_token_is_private_and_never_leaves(world):
    sign_in(world)
    assert stat.S_IMODE(world.yahoo.path.stat().st_mode) == 0o600
    for path in ("/yahoo", "/board", "/league", "/rosters"):
        assert "refresh" not in world("GET", path).text.replace("last_successful_refresh", "")
    world("DELETE", "/yahoo")
    assert not world.yahoo.path.exists()
    assert world("GET", "/yahoo").json()["connected"] is False


def test_an_expired_token_is_renewed(world):
    sign_in(world)
    token = json.loads(world.yahoo.path.read_text())
    world.yahoo.path.write_text(json.dumps({**token, "expires_at": 0}))
    assert world("GET", "/yahoo/leagues").is_success
    assert json.loads(world.yahoo.path.read_text())["access_token"] == "second"


def test_the_whole_address_works_only_for_this_sign_in(world):
    world("POST", "/yahoo/start")
    address = "https://localhost:8000/?code=goodcode&state="
    assert world("POST", "/yahoo/finish", answer=address + "other").status_code == 502
    assert world("POST", "/yahoo/finish", answer=address + world.yahoo.state).is_success


def test_problems_are_explained(world):
    world("POST", "/yahoo/start")
    assert "did not accept" in world("POST", "/yahoo/finish", answer="wrongcode").json()["detail"]
    sign_in(world)
    assert "cannot see" in world("POST", "/yahoo/sync", league_id="888").json()["detail"]
    assert world("POST", "/yahoo/sync", league_id="777/../x").status_code == 422
    world.fake.approved = False
    assert "approval" in world("GET", "/yahoo/leagues").json()["detail"]
    world.fake.approved, world.fake.stats = True, ["PTS", "REB"]
    assert "nine" in world("POST", "/yahoo/sync", league_id="777").json()["detail"]
    world.fake.stats, world.fake.mine = ["PTS"], None
    assert world("GET", "/board").json()["status"] == "blocked"  # nothing was saved


def test_nothing_contacts_yahoo_without_an_app(tmp_path):
    yahoo = Yahoo(Settings(_env_file=None), tmp_path / "t.json")
    assert not yahoo.configured and not yahoo.connected
    with pytest.raises(YahooError, match="YAHOO_CLIENT_ID"):
        yahoo.start()
