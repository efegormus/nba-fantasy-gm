"""Read a league from Yahoo with the person's own sign-in.

Yahoo decides who may use this: an app needs its approval before the fantasy API answers.
Without YAHOO_CLIENT_ID and YAHOO_CLIENT_SECRET in .env nothing here contacts Yahoo.
Only reading is implemented. The app never sees a Yahoo password: the person signs in on
Yahoo's page and brings back a code.
"""

import json
import os
import re
import secrets
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from .projections import link_players
from .schemas import LeagueTable, Player, Rules, Snapshot

LOGIN = "https://api.login.yahoo.com/oauth2"
API = "https://fantasysports.yahooapis.com/fantasy/v2"
SLOTS = {"PG", "SG", "G", "SF", "PF", "F", "C", "UTIL", "BN", "IL", "IL+"}
POSITIONS = SLOTS - {"BN", "IL", "IL+"}
NINE = {"FG%", "FT%", "3PTM", "PTS", "REB", "AST", "ST", "BLK", "TO"}


class YahooError(RuntimeError):
    """A problem the person can act on, in words for the page."""


class Yahoo:
    def __init__(self, settings, token_path=Path("data/yahoo_token.json"), client=None):
        self.id, self.secret = settings.yahoo_client_id, settings.yahoo_client_secret
        self.redirect = settings.yahoo_redirect_uri
        self.path = Path(token_path)
        self.client = client or httpx.Client(timeout=30)
        self.state = None

    @property
    def configured(self):
        return bool(self.id and self.secret)

    @property
    def connected(self):
        return self.configured and self.path.exists()

    # Signing in

    def start(self):
        """The Yahoo page where the person allows reading."""
        if not self.configured:
            raise YahooError("Add YAHOO_CLIENT_ID and YAHOO_CLIENT_SECRET to .env first.")
        self.state = secrets.token_urlsafe(24)
        query = {
            "client_id": self.id,
            "redirect_uri": self.redirect,
            "response_type": "code",
            "state": self.state,
        }
        return f"{LOGIN}/request_auth?{urlencode(query)}"

    def finish(self, answer):
        """Accepts the code itself, or the whole address Yahoo sent the browser to."""
        answer = answer.strip()
        if "code=" in answer:
            query = parse_qs(urlparse(answer).query or answer)
            if self.state is None or query.get("state", [""])[0] != self.state:
                raise YahooError("This address belongs to another sign-in. Start again.")
            answer = query["code"][0]
        if not re.fullmatch(r"[\w.~-]{4,500}", answer):
            raise YahooError("That does not look like a code from Yahoo.")
        self._token({"grant_type": "authorization_code", "code": answer})
        self.state = None

    def disconnect(self):
        self.path.unlink(missing_ok=True)

    def _token(self, grant):
        reply = self.client.post(
            f"{LOGIN}/get_token",
            data={**grant, "redirect_uri": self.redirect},
            auth=(self.id, self.secret),
        )
        if reply.status_code != 200:
            raise YahooError("Yahoo did not accept the sign-in. Connect again.")
        token = reply.json()
        kept = {
            "access_token": token["access_token"],
            "refresh_token": token.get("refresh_token") or grant.get("refresh_token"),
            "expires_at": time.time() + int(token.get("expires_in", 3600)) - 60,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        part = self.path.with_suffix(".part")
        part.unlink(missing_ok=True)
        # Readable by this user only, from the moment it exists.
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            json.dump(kept, file)
        part.replace(self.path)
        return kept

    # Reading

    def get(self, path):
        if not self.connected:
            raise YahooError("Connect Yahoo first.")
        token = json.loads(self.path.read_text())
        if token["expires_at"] <= time.time():
            token = self._token(
                {"grant_type": "refresh_token", "refresh_token": token["refresh_token"]}
            )
        reply = self.client.get(
            f"{API}/{path}", headers={"Authorization": f"Bearer {token['access_token']}"}
        )
        if reply.status_code == 200:
            return ET.fromstring(reply.content)
        said = reply.text.lower()
        if "not authorized to perform" in said or "additional_authorization_required" in said:
            raise YahooError(
                "Yahoo has not switched on fantasy access for this app yet. "
                "Apply at https://sports.yahoo.com/developer/access/ and wait for its approval."
            )
        if reply.status_code == 401:
            raise YahooError("The Yahoo sign-in has ended. Connect again.")
        if reply.status_code in (403, 404):
            raise YahooError("This Yahoo account cannot see the league. Is it the right account?")
        raise YahooError(f"Yahoo answered with an error ({reply.status_code}). Try again later.")

    def leagues(self):
        """This season's NBA leagues of the person who signed in, private ones included."""
        return read_leagues(self.get("users;use_login=1/games;game_keys=nba/leagues"))

    def league(self, league_id):
        key = f"league/nba.l.{league_id}"
        return (
            read_settings(self.get(f"{key}/settings")),
            read_teams(self.get(f"{key}/teams/roster")),
            read_matchups(self.get(f"{key}/scoreboard")),
        )

    def table(self, league_id, settings):
        """Standings and every remaining matchup, or None once the playoffs have begun."""
        key = f"league/nba.l.{league_id}"
        now, last = settings["current_week"], settings["end_week"]
        playoffs = settings["playoff_start"]
        if not (now and last and playoffs and settings["playoff_teams"]) or now >= playoffs:
            return None
        weeks = ",".join(str(n) for n in range(now, last + 1))
        return LeagueTable(
            current_week=now,
            each_category=settings["scoring"] != "headone",
            playoff_teams=settings["playoff_teams"],
            playoff_start=playoffs,
            reseed=settings["reseed"],
            weeks=read_weeks(
                self.get("game/nba/game_weeks"),
                self.get(f"{key}/scoreboard;week={weeks}"),
                range(now, last + 1),
            ),
            record=read_standings(self.get(f"{key}/standings")),
        )


# Yahoo's XML. Names are matched without the namespace.


def local(node):
    return node.tag.rsplit("}", 1)[-1]


def every(node, name):
    return [child for child in node.iter() if local(child) == name]


def text(node, *path):
    """The text at a path of direct children, or None."""
    for name in path:
        node = next((child for child in node if local(child) == name), None)
        if node is None:
            return None
    return (node.text or "").strip() or None


def read_leagues(root):
    return [
        {"id": text(node, "league_id"), "name": text(node, "name")}
        for node in every(root, "league")
        if text(node, "league_id")
    ]


def number(root, name):
    found = next((n.text for n in every(root, name) if n.text), None)
    return int(found) if found and found.strip().isdigit() else None


def read_weeks(calendar, scoreboard, wanted):
    """The dates of every week, and its matchups as far as Yahoo knows them."""
    pairs = {}
    for node in every(scoreboard, "matchup"):
        week, keys = text(node, "week"), [text(t, "team_key") for t in every(node, "team")]
        if week and len(keys) == 2 and text(node, "is_consolation") != "1":
            pairs.setdefault(int(week), []).append(tuple(keys))
    return [
        {
            "week": int(text(node, "week")),
            "start": text(node, "start"),
            "end": text(node, "end"),
            "pairs": pairs.get(int(text(node, "week")), []),
        }
        for node in every(calendar, "game_week")
        if int(text(node, "week")) in wanted
    ]


def read_standings(root):
    return {
        text(team, "team_key"): tuple(
            int(text(team, "team_standings", "outcome_totals", kind) or 0)
            for kind in ("wins", "losses", "ties")
        )
        for team in every(root, "team")
    }


def read_settings(root):
    slots = {}
    for node in every(root, "roster_position"):
        slot = (text(node, "position") or "").upper()
        if slot in SLOTS:
            slots[slot] = slots.get(slot, 0) + int(text(node, "count") or 0)
    adds = next((n.text for n in every(root, "max_weekly_adds") if n.text), None)
    names = {
        text(stat, "display_name")
        for stat in every(root, "stat")
        if text(stat, "is_only_display_stat") != "1"
    }
    return {
        "rules": Rules(roster_slots=slots, weekly_acquisition_limit=int(adds) if adds else None),
        "categories": names - {None},
        "scoring": next((n.text for n in every(root, "scoring_type") if n.text), None),
        "current_week": number(root, "current_week"),
        "end_week": number(root, "end_week"),
        "playoff_start": number(root, "playoff_start_week"),
        "playoff_teams": number(root, "num_playoff_teams"),
        "reseed": number(root, "uses_playoff_reseeding") == 1,
    }


def read_teams(root):
    teams = []
    for node in every(root, "team"):
        players = []
        for p in every(node, "player"):
            listed = [
                n.text.strip().upper()
                for block in every(p, "eligible_positions")
                for n in block
                if n.text
            ]
            players.append(
                {
                    "yahoo_id": text(p, "player_id"),
                    "name": text(p, "name", "full"),
                    "positions": [x for x in listed if x in POSITIONS],
                    "injury_slots": [x for x in listed if x in ("IL", "IL+")],
                    "status": text(p, "status"),
                }
            )
        teams.append(
            {
                "id": text(node, "team_key"),
                "name": text(node, "name"),
                "mine": text(node, "is_owned_by_current_login") == "1",
                "players": players,
            }
        )
    return teams


def read_matchups(root):
    pairs = {}
    for node in every(root, "matchup"):
        keys = [text(team, "team_key") for team in every(node, "team")]
        if len(keys) == 2:
            pairs[keys[0]], pairs[keys[1]] = keys[1], keys[0]
    return pairs


def to_snapshot(teams, table, league_id, league=None):
    """An import with every team, and everybody else in the box scores as a free agent."""
    players = [
        Player(
            id=f"yahoo-{p['yahoo_id']}",
            name=p["name"],
            yahoo_id=p["yahoo_id"],
            positions=p["positions"],
            injury_slots_eligible=p["injury_slots"],
            reported_status=p["status"],
            team_id=team["id"],
            availability="rostered",
        )
        for team in teams
        for p in team["players"]
    ]
    linked, _ = link_players(players, table)
    players = [
        p.model_copy(update={"id": f"espn-{linked[p.id]}", "espn_id": linked[p.id]})
        if p.id in linked
        else p
        for p in players
    ]
    taken = set(linked.values())
    free = [
        Player(id=f"espn-{key}", name=row["player"], espn_id=int(key), availability="free_agent")
        for key, row in table.iterrows()
        if key not in taken
    ]
    return Snapshot(
        mode="real",
        league_id=league_id,
        source="yahoo",
        league=league,
        effective_at=datetime.now(timezone.utc),
        teams=[{"id": t["id"], "name": t["name"]} for t in teams],
        players=[p.model_dump() for p in players + free],
    )
