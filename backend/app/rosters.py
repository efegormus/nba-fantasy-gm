"""Turn pasted rosters into a league import.

Teams are separated by an empty line. The first line of each is the team's name, the rest are
its players, one per line. Lines copied from Yahoo, such as "Jalen Brunson NYK - PG,SG", bring
positions along. Nothing is guessed: a name that does not fit exactly one NBA player is
returned with suggestions, and it is up to the person to settle it.
"""

import difflib
import re
from datetime import datetime, timezone

from fantasy_gm.trade import simplify

from .projections import link_players
from .schemas import Player, Snapshot

POSITIONS = {"PG", "SG", "G", "SF", "PF", "F", "C", "UTIL"}
TAIL = re.compile(r"\s+[A-Za-z]{2,4}\s*-\s*([A-Za-z+,/ ]+)$")
# A line that only holds "NYK - PG,SG" belongs to the name above it.
ONLY_TAIL = re.compile(
    r"^[A-Za-z]{2,4}\s*-\s*(?:(?:PG|SG|G|SF|PF|F|C|Util|IL\+?)[,/ ]*)+$", re.IGNORECASE
)
# Link texts that come along when a Yahoo page is copied.
NOISE = {"player note", "player notes", "new player note", "no new player notes", "video forecast"}
MAX_TEAMS, MAX_PLAYERS = 30, 40


def read_line(line):
    """A player's name and, when the line has them, his positions."""
    line = re.sub(r"^\s*(?:\d+[.)]|[-*•])\s+", "", line).strip()
    found = TAIL.search(line)
    if not found:
        return line, []
    listed = [p.strip().upper() for p in re.split(r"[,/]", found[1])]
    return line[: found.start()].strip(), [p for p in listed if p in POSITIONS]


def tidy(block):
    """The lines of one team, without link texts and with split lines joined again."""
    lines = []
    for line in (line.strip() for line in block.splitlines()):
        if not line or line.casefold() in NOISE:
            continue
        if ONLY_TAIL.match(line) and len(lines) > 1:
            lines[-1] += " " + line
        else:
            lines.append(line)
    return lines


def read_teams(text):
    blocks = [tidy(b) for b in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip())]
    teams = [block for block in blocks if block]
    if len(teams) < 2:
        raise ValueError("Paste at least two teams, with an empty line between them.")
    if len(teams) > MAX_TEAMS or any(len(team) > MAX_PLAYERS + 1 for team in teams):
        raise ValueError(f"Up to {MAX_TEAMS} teams with {MAX_PLAYERS} players each are supported.")
    names = [team[0] for team in teams]
    if len({name.casefold() for name in names}) < len(names):
        raise ValueError("Two teams have the same name.")
    for team in teams:
        if len(team) == 1:
            raise ValueError(f"{team[0]} has no players. Is there an empty line too many?")
    return [(team[0], [read_line(line) for line in team[1:]]) for team in teams]


def team_id(name):
    """Stays the same between imports, so the choice of team and opponent survives an update."""
    return "team-" + (re.sub(r"[^a-z0-9]+", "-", simplify(name)).strip("-") or name.strip())[:80]


def suggestions(name, table):
    wanted = simplify(name)
    by_name = {}
    for full in table["player"]:
        by_name.setdefault(simplify(full), full)
    words = wanted.split()
    shared = [n for n in by_name if words and words[-1] in n.split()]
    close = difflib.get_close_matches(wanted, by_name, n=3, cutoff=0.6)
    return [by_name[n] for n in dict.fromkeys([*close, *shared])][:4]


def read_rosters(text, table):
    """Every team with its players, each linked to a box score ID or explained."""
    teams = read_teams(text)
    everyone = [
        Player(id=f"{t}:{n}", name=name, availability="free_agent")
        for t, (_, players) in enumerate(teams)
        for n, (name, _) in enumerate(players)
        if name
    ]
    linked, unmatched = link_players(everyone, table)
    return [
        {
            "id": team_id(team),
            "name": team,
            "players": [
                {
                    "name": name,
                    "positions": positions,
                    "espn_id": linked.get(f"{t}:{n}"),
                    "nba_name": table["player"].get(linked.get(f"{t}:{n}")),
                    "problem": unmatched.get(f"{t}:{n}"),
                    "suggestions": suggestions(name, table) if f"{t}:{n}" in unmatched else [],
                }
                for n, (name, positions) in enumerate(players)
            ],
        }
        for t, (team, players) in enumerate(teams)
    ]


def build_snapshot(text, table, league_id, now=None):
    """The import for these rosters. Everybody else in the box scores becomes a free agent.

    That last step is only right when the text holds every team, which the person confirms.
    """
    teams, players, taken = read_rosters(text, table), [], set()
    if len({team["id"] for team in teams}) < len(teams):
        raise ValueError("Two team names are too similar. Change one of them.")
    for team in teams:
        for n, p in enumerate(team["players"]):
            known = p["espn_id"] is not None
            taken.add(p["espn_id"])
            players.append(
                {
                    "id": f"espn-{p['espn_id']}" if known else f"{team['id']}-unknown-{n}",
                    "name": p["nba_name"] if known else p["name"],
                    "positions": p["positions"],
                    "espn_id": p["espn_id"],
                    "team_id": team["id"],
                    "availability": "rostered",
                }
            )
    for box_id, row in table.iterrows():
        if box_id not in taken:
            players.append(
                {
                    "id": f"espn-{box_id}",
                    "name": row["player"],
                    "espn_id": int(box_id),
                    "availability": "free_agent",
                }
            )
    return Snapshot(
        mode="real",
        league_id=league_id,
        source="manual",
        effective_at=now or datetime.now(timezone.utc),
        teams=[{"id": team["id"], "name": team["name"]} for team in teams],
        players=players,
    )


def as_text(snapshot):
    """Rosters in the form they are pasted in, for editing."""
    blocks = []
    for team in snapshot.teams:
        lines = [team.name]
        for p in snapshot.players:
            if p.team_id == team.id:
                tail = f" NBA - {','.join(p.positions)}" if p.positions else ""
                lines.append(p.name + tail)
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def confirmed(snapshot, now=None):
    """The same rosters, declared to be right as of now."""
    now = now or datetime.now(timezone.utc)
    teams = [
        team
        if not team.acquisitions
        or team.acquisitions.period_start <= now < team.acquisitions.period_end
        else team.model_copy(update={"acquisitions": None})
        for team in snapshot.teams
    ]
    fresh = snapshot.model_copy(update={"effective_at": now, "teams": teams})
    return Snapshot.model_validate(fresh.model_dump(mode="json"))
