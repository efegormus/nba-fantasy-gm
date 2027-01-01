import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .analytics import category_totals
from .agent import GMTools, run_workflow
from .board import board
from .config import Settings, get_settings
from .demo import demo_snapshot
from .projections import Projector, public
from .providers import parse_import
from .league import forecast
from .schemas import Availability, LeagueSetup, Mode, Snapshot
from .service import LeagueService
from .storage import database
from .yahoo import NINE, Yahoo, YahooError, to_snapshot
from .rosters import confirmed, two_teams
from .run_history import RunHistory


WEB = Path(__file__).resolve().parents[2] / "web"


class AgentRequest(BaseModel):
    question: str = Field(
        default="Review my waiver, trade and news opportunities", min_length=1, max_length=2000
    )
    use_local_ai: bool = False


class Opponent(BaseModel):
    team_id: str | None


class Matchup(BaseModel):
    mine: list[int] = Field(max_length=40)
    theirs: list[int] = Field(max_length=40)
    opponent: str = Field(default="Opponent", min_length=1, max_length=60)


class Taken(BaseModel):
    player_id: str
    taken: bool = True


class Strategy(BaseModel):
    punt: list[str] = Field(max_length=9)


class YahooLeague(BaseModel):
    league_id: str = Field(pattern=r"^[1-9][0-9]{0,11}$")


class YahooAnswer(BaseModel):
    answer: str = Field(min_length=1, max_length=3000)


class Mark(BaseModel):
    player_id: str
    mark: Availability | None = Field(description="None leaves it to the model")


class ImportRequest(BaseModel):
    format: str
    text: str = Field(max_length=5_000_000)
    metadata: dict | None = None


def create_app(
    settings: Settings | None = None,
    sessions=None,
    projector: Projector | None = None,
    yahoo: Yahoo | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    if sessions is None:
        Path("data").mkdir(exist_ok=True)
        _, sessions = database(settings.database_url)
    service = LeagueService(sessions, settings)
    history = RunHistory(sessions)
    projector = projector or Projector()
    yahoo = yahoo or Yahoo(settings)

    @asynccontextmanager
    async def lifespan(app):
        if len(settings.local_api_token) < 32:
            raise RuntimeError(
                "Set LOCAL_API_TOKEN to a randomly generated token of at least 32 characters in .env"
            )
        yield

    app = FastAPI(title="Fantasy Board", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Authorization", "Content-Type"],
    )

    def authorized(request: Request, authorization: str = Header(default="")):
        # The website is served from here, so its own address counts as allowed.
        allowed = [*settings.allowed_origins, str(request.base_url).rstrip("/")]
        if request.headers.get("origin") and request.headers["origin"] not in allowed:
            raise HTTPException(403, "Origin not allowed")
        if len(settings.local_api_token) < 32 or not secrets.compare_digest(
            authorization, "Bearer " + settings.local_api_token
        ):
            raise HTTPException(401, "Local pairing token required")

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=422, content={"detail": str(exc)})

    def projected(mode, snapshot):
        return projector.current(snapshot, service.setup(mode).availability)

    @app.exception_handler(YahooError)
    async def yahoo_problem(request, exc):
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=502, content={"detail": str(exc)})

    @app.get("/health")
    def health():
        return {"status": "ok", "yahoo_api": "configured" if yahoo.configured else "disabled"}

    @app.get("/api/v1/league", dependencies=[Depends(authorized)])
    def league(mode: Mode = "real"):
        return service.status(mode)

    @app.put("/api/v1/league", dependencies=[Depends(authorized)])
    def update(setup: LeagueSetup, mode: Mode = "real"):
        service.save_setup(mode, setup)
        return service.status(mode)

    @app.post("/api/v1/imports/preview", dependencies=[Depends(authorized)])
    def preview(payload: ImportRequest, mode: Mode = "real"):
        snapshot = parse_import(payload.text, payload.format, payload.metadata)
        service.validate(mode, snapshot)
        return snapshot.model_dump(mode="json")

    @app.post("/api/v1/imports", dependencies=[Depends(authorized)])
    def commit(snapshot: Snapshot, mode: Mode = "real"):
        return service.import_snapshot(mode, snapshot)

    @app.post("/api/v1/demo", dependencies=[Depends(authorized)])
    def demo():
        return service.import_snapshot("demo", demo_snapshot())

    @app.get("/api/v1/team", dependencies=[Depends(authorized)])
    def team(mode: Mode = "real"):
        setup, record = service.setup(mode), service.latest(mode)
        if not setup.managed_team_id or not record:
            raise HTTPException(409, "Import a league and select your team in League Setup")
        roster = [
            p
            for p in Snapshot.model_validate(record.data).players
            if p.team_id == setup.managed_team_id
        ]
        return {"mode": mode, "team_id": setup.managed_team_id, "totals": category_totals(roster)}

    @app.post("/api/v1/agent/run", dependencies=[Depends(authorized)])
    def agent_run(payload: AgentRequest, mode: Mode = "real"):
        record = service.latest(mode)
        status = service.status(mode, record=record)
        snapshot = Snapshot.model_validate(record.data) if record else None
        report = run_workflow(
            GMTools(status, snapshot, projected(mode, snapshot)),
            settings,
            payload.question,
            payload.use_local_ai,
        )
        scope = "demo" if mode == "demo" else "real:" + status["league_id"]
        saved = history.save(scope, record, status, payload.question, report)
        return {**report, "run_id": saved.id, "snapshot_id": saved.snapshot_id}

    @app.get("/api/v1/projections", dependencies=[Depends(authorized)])
    def projections(mode: Mode = "real"):
        setup, record = service.setup(mode), service.latest(mode)
        snapshot = Snapshot.model_validate(record.data) if record else None
        result = projected(mode, snapshot)
        roster = []
        if result["status"] == "ready" and setup.managed_team_id:
            tools = GMTools(service.status(mode, record=record), snapshot, result)
            roster = tools.projected_roster()
        return {**public(result), "roster": roster}

    @app.get("/api/v1/board", dependencies=[Depends(authorized)])
    def board_view(mode: Mode = "real"):
        record = service.latest(mode)
        snapshot = Snapshot.model_validate(record.data) if record else None
        status = service.status(mode, record=record)
        return board(GMTools(status, snapshot, projected(mode, snapshot), lenient=True))

    def nba_players():
        table = projector.players()
        if table is None:
            raise HTTPException(409, "Update NBA data first. Names are checked against it.")
        return table

    def latest_snapshot():
        record = service.latest("real")
        return Snapshot.model_validate(record.data) if record else None

    @app.get("/api/v1/rosters", dependencies=[Depends(authorized)])
    def rosters():
        setup, snapshot = service.setup("real"), latest_snapshot()
        return {
            "teams": [t.model_dump(include={"id", "name"}) for t in snapshot.teams]
            if snapshot
            else [],
            "team_id": setup.managed_team_id,
            "opponent_id": setup.opponent_team_id,
            "source": snapshot.source if snapshot else None,
            "complete": snapshot.complete if snapshot else None,
            "matchup": {
                side: [p.espn_id for p in snapshot.players if p.team_id == team and p.espn_id]
                if snapshot and team
                else []
                for side, team in (
                    ("mine", setup.managed_team_id),
                    ("theirs", setup.opponent_team_id),
                )
            },
        }

    @app.post("/api/v1/rosters/confirm", dependencies=[Depends(authorized)])
    def confirm_rosters():
        snapshot = latest_snapshot()
        if snapshot is None:
            raise HTTPException(409, "There are no rosters to confirm yet.")
        service.import_snapshot("real", confirmed(snapshot))
        return {"confirmed": True}

    def use(snapshot, **choices):
        """Save rosters together with whose they are."""
        service.import_snapshot("real", snapshot)
        setup = service.setup("real").model_copy(update=choices)
        service.save_setup("real", setup)

    @app.get("/api/v1/players", dependencies=[Depends(authorized)])
    def players():
        table = nba_players()
        return {
            "players": [
                {"id": int(key), "name": row["player"], "team": row["team"]}
                for key, row in table.sort_values("player").iterrows()
            ]
        }

    @app.post("/api/v1/matchup", dependencies=[Depends(authorized)])
    def save_matchup(payload: Matchup):
        league_id = service.status("real")["league_id"]
        names = ("My team", payload.opponent)
        snapshot = two_teams(payload.mine, payload.theirs, nba_players(), league_id, names)
        use(snapshot, managed_team_id="matchup-mine", opponent_team_id="matchup-theirs")
        return {"saved": 2}

    @app.get("/api/v1/league/forecast", dependencies=[Depends(authorized)])
    def league_forecast(mode: Mode = "real"):
        record = service.latest(mode)
        snapshot = Snapshot.model_validate(record.data) if record else None
        status = service.status(mode, record=record)
        return forecast(GMTools(status, snapshot, projected(mode, snapshot), lenient=True))

    @app.put("/api/v1/taken", dependencies=[Depends(authorized)])
    def set_taken(payload: Taken):
        setup = service.setup("real")
        others = [i for i in setup.taken if i != payload.player_id]
        taken = [*others, payload.player_id] if payload.taken else others
        service.save_setup("real", setup.model_copy(update={"taken": taken[-500:]}))
        return {"taken": len(taken)}

    @app.get("/api/v1/yahoo", dependencies=[Depends(authorized)])
    def yahoo_status():
        return {"configured": yahoo.configured, "connected": yahoo.connected}

    @app.post("/api/v1/yahoo/start", dependencies=[Depends(authorized)])
    def yahoo_start():
        return {"url": yahoo.start()}

    @app.post("/api/v1/yahoo/finish", dependencies=[Depends(authorized)])
    def yahoo_finish(payload: YahooAnswer):
        yahoo.finish(payload.answer)
        return {"connected": True}

    @app.delete("/api/v1/yahoo", dependencies=[Depends(authorized)])
    def yahoo_disconnect():
        yahoo.disconnect()
        return {"connected": False}

    @app.get("/api/v1/yahoo/leagues", dependencies=[Depends(authorized)])
    def yahoo_leagues():
        return {"leagues": yahoo.leagues(), "current": service.status("real")["league_id"]}

    @app.post("/api/v1/yahoo/sync", dependencies=[Depends(authorized)])
    def yahoo_sync(payload: YahooLeague):
        table, league_id = nba_players(), payload.league_id
        league, teams, matchups = yahoo.league(league_id)
        if league["categories"] and league["categories"] != NINE:
            raise YahooError("This league does not use the nine standard categories.")
        mine = next((t["id"] for t in teams if t["mine"]), None)
        if mine is None:
            raise YahooError("None of the teams in this league belongs to this Yahoo account.")
        setup = service.setup("real")
        if league_id != service.status("real")["league_id"]:
            url = f"https://basketball.fantasysports.yahoo.com/nba/{league_id}"
            service.save_setup("real", setup.model_copy(update={"league_url": url}))
        rules = league["rules"].model_copy(
            update={"waiver_settings": service.setup("real").rules.waiver_settings}
        )
        use(
            to_snapshot(teams, table, league_id, yahoo.table(league_id, league)),
            managed_team_id=mine,
            opponent_team_id=matchups.get(mine),
            rules=rules,
        )
        return {"saved": len(teams), "opponent": bool(matchups.get(mine))}

    @app.put("/api/v1/opponent", dependencies=[Depends(authorized)])
    def set_opponent(payload: Opponent):
        setup = service.setup("real").model_copy(update={"opponent_team_id": payload.team_id})
        service.save_setup("real", setup)
        return {"opponent_id": payload.team_id}

    @app.get("/api/v1/strategy", dependencies=[Depends(authorized)])
    def strategy():
        record = service.latest("real")
        snapshot = Snapshot.model_validate(record.data) if record else None
        status = service.status("real", record=record)
        return GMTools(status, snapshot, projected("real", snapshot), lenient=True).strategies()

    @app.put("/api/v1/strategy", dependencies=[Depends(authorized)])
    def set_strategy(payload: Strategy):
        setup = LeagueSetup.model_validate(
            {**service.setup("real").model_dump(), "punt": payload.punt}
        )
        service.save_setup("real", setup)
        return {"punt": setup.punt}

    @app.put("/api/v1/availability", dependencies=[Depends(authorized)])
    def set_availability(payload: Mark):
        snapshot = latest_snapshot()
        if snapshot is None or payload.player_id not in {p.id for p in snapshot.players}:
            raise ValueError("This player is not in the current rosters.")
        setup = service.setup("real")
        marks = {k: v for k, v in setup.availability.items() if k != payload.player_id}
        if payload.mark:
            marks[payload.player_id] = payload.mark
        setup = LeagueSetup.model_validate(
            {**setup.model_dump(), "availability": {k: v.model_dump() for k, v in marks.items()}}
        )
        service.save_setup("real", setup)
        return {"player_id": payload.player_id, "mark": payload.mark}

    @app.post("/api/v1/projections/refresh", dependencies=[Depends(authorized)])
    def refresh_projections():
        try:
            return projector.refresh()
        except OSError as exc:
            raise HTTPException(502, f"NBA data could not be downloaded: {exc}") from exc

    @app.get("/api/v1/agent/runs", dependencies=[Depends(authorized)])
    def agent_runs(mode: Mode = "real", limit: int = Query(default=20, ge=1, le=100)):
        return {"runs": history.list(service.scope(mode), limit)}

    @app.get("/api/v1/agent/runs/{run_id}", dependencies=[Depends(authorized)])
    def agent_run_detail(run_id: int, mode: Mode = "real"):
        result = history.detail(service.scope(mode), run_id)
        if result is None:
            raise HTTPException(404, "Run not found in the selected league and mode")
        return result

    @app.get("/api/v1/recommendations", dependencies=[Depends(authorized)])
    def recommendations(mode: Mode = "real"):
        status = service.status(mode)
        return {
            "mode": mode,
            "league_id": status["league_id"],
            "freshness": status["freshness"],
            "last_successful_refresh": status["last_successful_refresh"],
            "items": [],
            "message": "Run the GM Workspace workflow to inspect provisional waiver/trade ideas and imported news.",
        }

    if WEB.is_dir():
        app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
    return app


app = create_app()
