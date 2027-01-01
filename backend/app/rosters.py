"""Rosters entered by hand for one matchup, and keeping saved rosters current."""

from datetime import datetime, timezone

from .schemas import Snapshot


def two_teams(mine, theirs, table, league_id, names=("My team", "Opponent")):
    """Only this matchup. Nobody knows who is free, so the import says that it is incomplete."""
    if not mine or not theirs:
        raise ValueError("Add players to both teams.")
    if len({*mine, *theirs}) < len(mine) + len(theirs):
        raise ValueError("A player can only be on one team.")
    if unknown := {*mine, *theirs} - set(table.index):
        raise ValueError(f"Unknown players: {sorted(unknown)}")
    owner = {key: "matchup-mine" for key in mine} | {key: "matchup-theirs" for key in theirs}
    return Snapshot(
        mode="real",
        league_id=league_id,
        source="manual",
        complete=False,
        effective_at=datetime.now(timezone.utc),
        teams=[
            {"id": "matchup-mine", "name": names[0]},
            {"id": "matchup-theirs", "name": names[1]},
        ],
        players=[
            {
                "id": f"espn-{key}",
                "name": row["player"],
                "espn_id": int(key),
                "team_id": owner.get(key),
                "availability": "rostered" if key in owner else "free_agent",
            }
            for key, row in table.iterrows()
        ],
    )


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
