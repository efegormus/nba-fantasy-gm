"""Answers like Yahoo's sign-in and fantasy API, for tests without an account."""

from datetime import date, timedelta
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
        # This week is week 11; two weeks are left before three weeks of playoffs.
        self.week, self.playoffs, self.playoff_teams = 11, 13, 2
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
        elif f"nba.l.{self.league_id}/" not in path and "/game/nba/" not in path:
            return httpx.Response(403, text="You are not allowed to view this page")
        elif path.endswith("/settings"):
            slots = {"PG": 1, "SG": 1, "G": 1, "SF": 1, "PF": 1, "F": 1, "C": 2, "Util": 2}
            slots |= {"BN": 3, "IL": 1}
            body = f"<league><current_week>{self.week}</current_week><end_week>15</end_week><settings><scoring_type>head</scoring_type><playoff_start_week>{self.playoffs}</playoff_start_week><num_playoff_teams>{self.playoff_teams}</num_playoff_teams><uses_playoff_reseeding>0</uses_playoff_reseeding><max_weekly_adds>4</max_weekly_adds><roster_positions>"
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
        elif path.endswith("/game/nba/game_weeks"):
            monday = date.today() - timedelta(days=date.today().weekday())
            body = "<game><game_weeks>"
            for week in range(1, 24):
                start = monday + timedelta(days=7 * (week - self.week))
                body += f"<game_week><week>{week}</week><start>{start}</start>"
                body += f"<end>{start + timedelta(days=6)}</end></game_week>"
            body += "</game_weeks></game>"
        elif path.endswith("/standings"):
            body = "<league><standings><teams>"
            for n in range(len(self.teams)):
                totals = f"<wins>{50 - n}</wins><losses>{40 + n}</losses><ties>0</ties>"
                body += f"<team><team_key>{self.key(n)}</team_key><team_standings>"
                body += f"<outcome_totals>{totals}</outcome_totals></team_standings></team>"
            body += "</teams></standings></league>"
        elif "/scoreboard;week=" in path:
            body = "<league><scoreboard><matchups>"
            for week in range(self.week, self.playoffs):
                for pair in self.pairs:
                    body += f"<matchup><week>{week}</week><teams>"
                    body += "".join(
                        f"<team><team_key>{self.key(n)}</team_key></team>" for n in pair
                    )
                    body += "</teams></matchup>"
            body += "</matchups></scoreboard></league>"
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
