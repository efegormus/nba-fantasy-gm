"""Everything the website's board shows, in one read-only answer."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
from fantasy_gm.matchup import lines, win_chances

from .agent import ORDER, GMTools


def shown(line):
    """Nine numbers as people read them: turnovers positive, a missing percentage as null."""
    values = [None if np.isnan(v) else round(float(v), 4) for v in np.append(line[:-1], -line[-1])]
    return dict(zip(ORDER, values, strict=True))


def chances(values):
    return dict(zip(ORDER, np.round(values, 4).tolist(), strict=True))


def average(teams):
    table = lines(teams)
    counts = (~np.isnan(table)).sum(axis=0)
    sums = np.nansum(table, axis=0)
    return shown(np.where(counts > 0, sums / np.maximum(counts, 1), np.nan))


def monday(day):
    return day - timedelta(days=day.weekday())


def board(tools: GMTools, now: datetime | None = None) -> dict:
    reason = tools.prerequisites()
    if reason is None and not tools.projected:
        reason = tools.projections["reason"]
    saved = tools.snapshot and tools.snapshot.effective_at
    zone = ZoneInfo("America/New_York")
    today = (now or datetime.now(zone)).astimezone(zone).date()
    entered = saved.astimezone(zone).date() if saved else None
    # An opponent is only right for the week he was chosen in.
    new_week = bool(entered and monday(entered) < monday(today))
    about = {
        "source": tools.snapshot.source if tools.snapshot else None,
        "league_id": tools.status["league_id"],
        "entered": str(entered) if entered else None,
        "new_week": new_week,
    }
    if reason:
        return {"status": "blocked", "reason": reason, **about}
    people = {p.id: p for p in tools.snapshot.players}
    teams = {t.id: t.name for t in tools.snapshot.teams}
    me = tools.team_id

    def card(player_id):
        player, known = people[player_id], tools.projections["players"].get(player_id)
        return {
            "id": player.id,
            "name": player.name,
            "nba_team": known["nba_team"] if known else None,
            "days": known["week"]["days"] if known else [False] * 7,
            "chance": known["week"]["chance"] if known else 0.0,
            "marked": known["marked"] if known else None,
            "reported": player.reported_status,
            "last_played": known["last_played"] if known else None,
        }

    def side(mine, others, days_left=7):
        return {
            "you": shown(lines(mine)),
            "them": average(others),
            "chance": chances(win_chances(mine, others, days_left=days_left)),
        }

    def swapped(leaves, joins):
        return month[me] - tools.line(people[leaves], "month") + tools.line(people[joins], "month")

    horizon, rosters, mine, against, days_left = tools.week()
    _, month = tools.projected_teams("month")
    month_others = np.array([total for team, total in month.items() if team != me])
    if not len(against) or not len(month_others):
        return {"status": "blocked", "reason": "No opposing roster."}
    waivers = tools.waiver_scout()

    def pickup(c):
        after = mine - tools.line(people[c["drop"]], horizon)
        after = after + tools.line(people[c["add"]], horizon)
        return {
            "joins": card(c["add"]),
            "leaves": c["drop"],
            "gain": c["category_gain"],
            "after": side(after, against, days_left),
        }

    pickups = [pickup(c) for c in waivers["candidates"]]
    advice = [{"category": c["category"], **pickup(c)} for c in waivers.get("advice", [])]

    def trade(c):
        partner = c["partner_team_id"]
        rest = np.array([total for team, total in month.items() if team not in (me, partner)])
        return {
            "joins": card(c["request"]),
            "leaves": c["offer"],
            "partner": teams[partner],
            "gain": c["your_category_gain"],
            "partner_gain": c["partner_category_gain"],
            "partner_changes": c["partner_win_chance_changes"],
            # A partner changes too, so both sides of a trade are measured without him.
            "before": side(month[me], rest),
            "after": side(swapped(c["offer"], c["request"]), rest),
        }

    traded = tools.trade_analyzer()
    trades = [trade(c) for c in traded["candidates"]]
    extra = ("category", "place", "partner_category", "partner_place")
    trade_advice = [{**{k: c[k] for k in extra}, **trade(c)} for c in traded.get("advice", [])]
    marks = tools.status["setup"].get("availability", {})
    start = date.fromisoformat(tools.projections["starts"])
    return {
        "status": "ready",
        **about,
        "old": tools.status["freshness"] != "FRESH",
        "taken": [
            {"id": i, "name": people[i].name}
            for i in tools.status["setup"].get("taken", [])
            if i in people
        ],
        "marked_free": [
            {"id": i, "name": people[i].name}
            for i in marks
            if i in people and people[i].team_id is None
        ],
        "team": teams[me],
        "complete": tools.snapshot.complete,
        "teams": [{"id": key, "name": name} for key, name in teams.items() if key != me],
        "opponent_id": tools.opponent_id,
        "opponent": teams[tools.opponent_id] if tools.opponent_id else None,
        "days_left": days_left,
        "categories": ORDER,
        "punt": tools.punt,
        "days": [str(start + timedelta(days=n)) for n in range(7)],
        "data_through": tools.projections["data_through"],
        "stale": tools.projections["stale"],
        "unmatched": [p["name"] for p in tools.projections["unmatched"] if p["rostered"]],
        "held_injured": waivers.get("held_injured", []),
        "too_good_to_drop": waivers.get("too_good_to_drop", []),
        "roster": [card(p.id) for p in rosters[me]],
        "opponent_roster": [card(p.id) for p in rosters.get(tools.opponent_id, [])],
        "week": side(mine, against, days_left),
        "month": side(month[me], month_others),
        "advice": advice,
        "pickups": pickups,
        "trades": trades,
        "trade_advice": trade_advice,
    }
