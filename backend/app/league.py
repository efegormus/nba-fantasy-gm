"""The whole league: who leads each category, how the table should end, and the playoffs."""

import math

import numpy as np
from fantasy_gm.matchup import lines
from fantasy_gm.season import League, simulate

from .agent import ORDER, STAT_ORDER, GMTools
from .board import shown


def ranks(values):
    """Place of every team in one category, 1 for the best. Equal teams share a place."""
    return [1 + sum(other > value for other in values) for value in values]


def playoff_rounds(table):
    """Which of the remaining weeks belong to each round. Extra weeks make the last rounds longer."""
    first = next(n for n, week in enumerate(table.weeks) if week.week >= table.playoff_start)
    weeks = list(range(first, len(table.weeks)))
    rounds = math.ceil(math.log2(table.playoff_teams))
    if len(weeks) < rounds:
        return None
    return [sorted(part.tolist()) for part in np.array_split(weeks[::-1], rounds)][::-1]


def forecast(tools: GMTools) -> dict:
    def blocked(reason):
        return {"status": "blocked", "reason": reason}

    if tools.snapshot is None:
        return blocked("No league has been read yet.")
    if reason := tools.prerequisites():
        return blocked(reason)
    if not tools.projected:
        return blocked(tools.projections["reason"])
    if not tools.snapshot.complete:
        return blocked("The league table needs every team. It comes with Yahoo.")
    names = {t.id: t.name for t in tools.snapshot.teams}
    ids = list(names)
    known, table = tools.projections["players"], tools.snapshot.league
    _, month = tools.projected_teams("month")
    empty = np.zeros(len(STAT_ORDER))
    strength = lines(np.array([month.get(team, empty) for team in ids]))
    places = [ranks(np.nan_to_num(column, nan=-np.inf).tolist()) for column in strength.T]
    categories = [
        {
            "id": team,
            "name": names[team],
            "mine": team == tools.team_id,
            "values": shown(strength[n]),
            "places": {c: places[k][n] for k, c in enumerate(ORDER)},
            "average_place": round(sum(places[k][n] for k in range(len(ORDER))) / len(ORDER), 2),
        }
        for n, team in enumerate(ids)
    ]
    result = {
        "status": "ready",
        "categories": ORDER,
        "data_through": tools.projections["data_through"],
        "teams": sorted(categories, key=lambda row: row["average_place"]),
        "season": None,
    }
    rounds = playoff_rounds(table) if table else None
    if table is None or rounds is None:
        result["why_no_season"] = (
            "Yahoo has not given a schedule and standings, or the playoffs have begun."
        )
        return result

    # Every team in every week: the running week counts what was already played.
    weekly = np.zeros((len(table.weeks), len(ids), len(STAT_ORDER)))
    place = {team: n for n, team in enumerate(ids)}
    for player in tools.snapshot.players:
        if player.team_id and player.id in known:
            weekly[:, place[player.team_id]] += np.array(known[player.id]["season"])
    now, totals = tools.projected_teams("matchup")
    for team, players in now.items():
        weekly[0, place[team]] = totals[team] + sum(tools.played(p) for p in players)
    regular = [week for week in table.weeks if week.week < table.playoff_start]
    found = simulate(
        League(
            lines=np.nan_to_num(lines(weekly)),
            pairs=[[(place[a], place[b]) for a, b in week.pairs] for week in regular],
            record=np.array([table.record[team] for team in ids]),
            each_category=table.each_category,
            playoff_teams=min(table.playoff_teams, len(ids)),
            playoff_weeks=rounds,
            reseed=table.reseed,
            days_left=tools.projections["days_left"],
        )
    )

    def who(n):
        return (
            None
            if n is None
            else {"id": ids[n], "name": names[ids[n]], "mine": ids[n] == tools.team_id}
        )

    order = sorted(range(len(ids)), key=lambda n: found["place"][n])
    result["season"] = {
        "week": table.current_week,
        "each_category": table.each_category,
        "playoff_teams": table.playoff_teams,
        "table": [
            {
                **who(n),
                "place": position,
                "now": list(table.record[ids[n]]),
                "wins": round(float(found["wins"][n]), 1),
                "losses": round(float(found["played"][n] - found["wins"][n]), 1),
                "playoffs": round(float(found["playoffs"][n]), 3),
                "champion": round(float(found["champion"][n]), 3),
            }
            for position, n in enumerate(order, 1)
        ],
        "matchups": [
            {
                "teams": [who(n) for n in game["teams"]],
                "won": [round(float(game["won"]), 1), round(len(ORDER) - float(game["won"]), 1)],
                "chance": round(float(game["chance"]), 3),
            }
            for game in found["now"]
        ],
        "bracket": [
            [
                {
                    "teams": [who(n) for n in game["teams"]],
                    "winner": ids[game["winner"]],
                    "chance": round(game["chance"], 3) if "chance" in game else None,
                }
                for game in games
            ]
            for games in found["bracket"]
        ],
    }
    return result
