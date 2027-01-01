"""Everything the website's board shows, in one read-only answer."""

from datetime import date, timedelta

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


def board(tools: GMTools) -> dict:
    reason = tools.prerequisites()
    if reason is None and not tools.projected:
        reason = tools.projections["reason"]
    if reason:
        return {"status": "blocked", "reason": reason}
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
            "last_played": known["last_played"] if known else None,
        }

    def side(mine, others):
        return {
            "you": shown(lines(mine)),
            "them": average(others),
            "chance": chances(win_chances(mine, others)),
        }

    def swapped(totals, leaves, joins, horizon):
        return totals[me] - tools.line(people[leaves], horizon) + tools.line(people[joins], horizon)

    views = {}
    for horizon in ("week", "month"):
        rosters, totals = tools.projected_teams(horizon)
        others = np.array([total for team, total in totals.items() if team != me])
        if not len(others):
            return {"status": "blocked", "reason": "No opposing roster."}
        views[horizon] = (rosters, totals, others)
    rosters, week, week_others = views["week"]
    _, month, month_others = views["month"]

    waivers, pickups, trades = tools.waiver_scout(), [], []
    for c in waivers["candidates"]:
        after = swapped(week, c["drop"], c["add"], "week")
        pickups.append(
            {
                "joins": card(c["add"]),
                "leaves": c["drop"],
                "gain": c["category_gain"],
                "after": side(after, week_others),
            }
        )
    for c in tools.trade_analyzer()["candidates"]:
        partner = c["partner_team_id"]
        rest = np.array([total for team, total in month.items() if team not in (me, partner)])
        trades.append(
            {
                "joins": card(c["request"]),
                "leaves": c["offer"],
                "partner": teams[partner],
                "gain": c["your_category_gain"],
                "partner_gain": c["partner_category_gain"],
                # A partner changes too, so both sides of a trade are measured without him.
                "before": side(month[me], rest),
                "after": side(swapped(month, c["offer"], c["request"], "month"), rest),
            }
        )
    start = date.fromisoformat(tools.projections["starts"])
    return {
        "status": "ready",
        "team": teams[me],
        "categories": ORDER,
        "days": [str(start + timedelta(days=n)) for n in range(7)],
        "data_through": tools.projections["data_through"],
        "stale": tools.projections["stale"],
        "unmatched": [p["name"] for p in tools.projections["unmatched"] if p["rostered"]],
        "held_injured": waivers.get("held_injured", []),
        "roster": [card(p.id) for p in rosters[me]],
        "week": side(week[me], week_others),
        "month": side(month[me], month_others),
        "pickups": pickups,
        "trades": trades,
    }
