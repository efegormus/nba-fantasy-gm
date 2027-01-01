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
from .schemas import Availability, LeagueSetup, Mode, Snapshot
from .service import LeagueService
from .storage import database
from .rosters import as_text, build_snapshot, confirmed, read_rosters
from .run_history import RunHistory


WEB = Path(__file__).resolve().parents[2] / "web"


class AgentRequest(BaseModel):
    question: str = Field(
        default="Review my waiver, trade and news opportunities", min_length=1, max_length=2000
    )
    use_local_ai: bool = False


class RosterText(BaseModel):
    text: str = Field(max_length=60_000)


class RosterImport(RosterText):
    team_id: str
    opponent_id: str | None = None
    complete: bool = Field(description="The person confirmed that every team is included")


class Opponent(BaseModel):
    team_id: str | None


class Mark(BaseModel):
    player_id: str
    mark: Availability | None = Field(description="None leaves it to the model")


class ImportRequest(BaseModel):
    format: str
    text: str = Field(max_length=5_000_000)
    metadata: dict | None = None


def create_app(
    settings: Settings | None = None, sessions=None, projector: Projector | None = None
) -> FastAPI:
    settings = settings or get_settings()
    if sessions is None:
        Path("data").mkdir(exist_ok=True)
        _, sessions = database(settings.database_url)
    service = LeagueService(sessions, settings)
    history = RunHistory(sessions)
    projector = projector or Projector()

    @asynccontextmanager
    async def lifespan(app):
        if len(settings.local_api_token) < 32:
            raise RuntimeError(
                "Set LOCAL_API_TOKEN to a randomly generated token of at least 32 characters in .env"
            )
        yield

    app = FastAPI(title="Fantasy NBA GM", lifespan=lifespan)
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
        return projector.for_snapshot(snapshot, availability=service.setup(mode).availability)

    @app.get("/health")
    def health():
        return {"status": "ok", "yahoo_api": "disabled"}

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
        return board(GMTools(status, snapshot, projected(mode, snapshot)))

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
            "text": as_text(snapshot) if snapshot else "",
            "teams": [t.model_dump(include={"id", "name"}) for t in snapshot.teams]
            if snapshot
            else [],
            "team_id": setup.managed_team_id,
            "opponent_id": setup.opponent_team_id,
        }

    @app.post("/api/v1/rosters/check", dependencies=[Depends(authorized)])
    def check_rosters(payload: RosterText):
        return {"teams": read_rosters(payload.text, nba_players())}

    @app.post("/api/v1/rosters", dependencies=[Depends(authorized)])
    def save_rosters(payload: RosterImport):
        if not payload.complete:
            raise ValueError("Confirm that every team is included. Everyone else is a free agent.")
        league_id = service.status("real")["league_id"]
        snapshot = build_snapshot(payload.text, nba_players(), league_id)
        teams = {team.id for team in snapshot.teams}
        chosen = {payload.team_id, payload.opponent_id} - {None}
        if not chosen <= teams or payload.team_id == payload.opponent_id:
            raise ValueError("Choose your team, and an opponent other than yourself.")
        service.import_snapshot("real", snapshot)
        setup = service.setup("real").model_copy(
            update={"managed_team_id": payload.team_id, "opponent_team_id": payload.opponent_id}
        )
        service.save_setup("real", setup)
        return {"saved": len(snapshot.teams)}

    @app.post("/api/v1/rosters/confirm", dependencies=[Depends(authorized)])
    def confirm_rosters():
        snapshot = latest_snapshot()
        if snapshot is None:
            raise HTTPException(409, "There are no rosters to confirm yet.")
        service.import_snapshot("real", confirmed(snapshot))
        return {"confirmed": True}

    @app.put("/api/v1/opponent", dependencies=[Depends(authorized)])
    def set_opponent(payload: Opponent):
        setup = service.setup("real").model_copy(update={"opponent_team_id": payload.team_id})
        service.save_setup("real", setup)
        return {"opponent_id": payload.team_id}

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
