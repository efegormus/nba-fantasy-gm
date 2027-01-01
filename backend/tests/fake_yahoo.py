"""Answers like Yahoo's sign-in and fantasy API, for tests without an account."""

from urllib.parse import parse_qs
from xml.sax.saxutils import escape

import httpx

NS = 'xmlns="http://fantasysports.yahooapis.com/fantasy/v2/base.rng"'
STATS = ["FG%", "FT%", "3PTM", "PTS", "REB", "AST", "ST", "BLK", "TO"]


class FakeYahoo:
    def __init__(self, teams, league_id="210163", mine=0, pairs=((0, 1),)):
        """teams: [(name, [(player name, "PG,SG", status or None), ...]), ...]"""
        self.teams, self.league_id, self.mine, self.pairs = teams, league_id, mine, pairs
        self.approved, self.valid, self.calls, self.stats = True, {"first"}, [], STATS
        self.client = httpx.Client(transport=httpx.MockTransport(self.answer))

    def key(self, n):
        return f"466.l.{self.league_id}.t.{n + 1}"

    def answer(self, request):
        self.calls.append(str(request.url))
        if request.url.host == "api.login.yahoo.com":
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            if form.get("code") == "goodcode" or form.get("refresh_token") == "refresh":
                token = "second" if form["grant_type"] == "refresh_token" else "first"
                self.valid = {token}
                return httpx.Response(
                    200,
                    json={"access_token": token, "refresh_token": "refresh", "expires_in": 3600},
                )
            return httpx.Response(400, json={"error": "invalid_grant"})
        if request.headers.get("Authorization", "").removeprefix("Bearer ") not in self.valid:
            return httpx.Response(401, text="token_expired")
        if not self.approved:
            text = "This application is not authorized to perform this action"
            return httpx.Response(403, text=text)
        path = request.url.path
        if "/users;use_login=1/" in path:
            body = f"<league><league_key>466.l.{self.league_id}</league_key><league_id>{self.league_id}</league_id><name>Private league</name></league>"
        elif f"nba.l.{self.league_id}/" not in path:
            return httpx.Response(403, text="You are not allowed to view this page")
        elif path.endswith("/settings"):
            slots = {"PG": 1, "SG": 1, "G": 1, "SF": 1, "PF": 1, "F": 1, "C": 2, "Util": 2}
            slots |= {"BN": 3, "IL": 1}
            body = "<league><settings><scoring_type>head</scoring_type><max_weekly_adds>4</max_weekly_adds><roster_positions>"
            body += "".join(
                f"<roster_position><position>{p}</position><count>{n}</count></roster_position>"
                for p, n in slots.items()
            )
            body += "</roster_positions><stat_categories><stats>"
            body += "".join(f"<stat><display_name>{s}</display_name></stat>" for s in self.stats)
            body += "<stat><display_name>FGM/A</display_name><is_only_display_stat>1</is_only_display_stat></stat>"
            body += "</stats></stat_categories></settings></league>"
        elif path.endswith("/teams/roster"):
            body = "<league><teams>" + "".join(map(self.team, range(len(self.teams))))
            body += "</teams></league>"
        elif path.endswith("/scoreboard"):
            body = "<league><scoreboard><matchups>"
            for pair in self.pairs:
                body += "<matchup><teams>"
                body += "".join(f"<team><team_key>{self.key(n)}</team_key></team>" for n in pair)
                body += "</teams></matchup>"
            body += "</matchups></scoreboard></league>"
        else:
            return httpx.Response(404)
        return httpx.Response(
            200, text=f'<?xml version="1.0"?><fantasy_content {NS}>{body}</fantasy_content>'
        )

    def team(self, n):
        name, players = self.teams[n]
        mine = "<is_owned_by_current_login>1</is_owned_by_current_login>" if n == self.mine else ""
        body = f"<team><team_key>{self.key(n)}</team_key><name>{escape(name)}</name>{mine}<roster><players>"
        for i, (player, positions, status) in enumerate(players):
            listed = "".join(f"<position>{p}</position>" for p in positions.split(","))
            body += f"<player><player_id>{n * 100 + i}</player_id><name><full>{escape(player)}</full></name>"
            body += f"<status>{status}</status>" if status else ""
            body += f"<eligible_positions>{listed}<position>Util</position></eligible_positions></player>"
        return body + "</players></roster></team>"
