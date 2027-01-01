# Architecture

The backend is a modular monolith: validated schemas, configuration, providers, league service, snapshot storage, descriptive analytics and a bounded read-only GM workflow. Alembic owns schema creation. Streamlit calls the authenticated loopback REST API for league data. Its GM Workspace displays structured tool results and an execution trace.

`configuration` stores separate demo and real setup documents. `import_snapshot` stores immutable validated snapshots under `demo` or `real:<league_id>`. Current views use the newest successful snapshot for the requested scope. Switching leagues clears selected team and rules; data is never copied between scopes. Import provenance and league ID are validated before writes.

The original raw upload bytes are not retained; the validated normalized document is preserved. Fully normalized player/game/roster tables and raw-file provenance belong to the next data warehouse migration.

API routes:

- `GET /health`: public minimal health status
- `GET/PUT /api/v1/league?mode=real|demo`: status / setup
- `POST /api/v1/imports/preview`: validate CSV/JSON without mutation
- `POST /api/v1/imports`: commit a validated snapshot
- `POST /api/v1/demo`: generate only the fictional demo scope
- `GET /api/v1/team`: selected team's descriptive category totals
- `POST /api/v1/agent/run`: run and persist the bounded read-only GM workflow
- `GET /api/v1/agent/runs?mode=real|demo&limit=20`: newest saved reports, bounded to 100
- `GET /api/v1/agent/runs/{id}?mode=real|demo`: historical report and its original evidence, with scoped lookup
- `GET /api/v1/projections?mode=real|demo`: projection status, unmatched players and the managed roster's next 7 days
- `GET /api/v1/board?mode=real|demo`: everything the website shows, or the reason it cannot
- `GET /api/v1/rosters`, `POST /api/v1/rosters/confirm`: what is saved, and that it is still right
- `GET /api/v1/players`, `POST /api/v1/matchup`, `PUT /api/v1/taken`: names to choose from, this week's two teams, and who is not free after all
- `/api/v1/yahoo`, `/start`, `/finish`, `/leagues`, `/sync`: sign in with Yahoo and read one league
- `GET /api/v1/league/forecast`: places in every category, and the simulated season when Yahoo gave a schedule and standings
- `PUT /api/v1/availability`: mark a player as out, out until a date, or playing, or leave him to the model. Kept per league and dropped when he leaves the rosters
- `PUT /api/v1/opponent`: this week's opponent, or none for the league average
- `POST /api/v1/projections/refresh`: download the latest box scores and schedule
- `GET /api/v1/recommendations`: compatibility empty state directing users to GM Workspace

All data endpoints require a random local bearer token. Origin headers, when present, must match an explicit allowlist. No wildcard CORS. The Chrome background worker alone holds the local pairing token; content messages have constrained sender and payload checks. The sidebar receives connection metadata, not private rosters or tokens. React escapes displayed text and Shadow DOM isolates styling.

`fantasy_gm` holds the projections and has no knowledge of leagues or the API. `app.projections` connects the two: it links imported players to NBA players and never changes a snapshot. The box scores are public files from GitHub, fetched only on request.

The website in `web/` is plain HTML, CSS and JavaScript without a build step, served from `/`. The files are public and hold only a sample league. `scripts/open_site.py` passes the local token after `#` in the address, a part that browsers never send to a server; the page keeps it in local storage for this address, so new tabs stay signed in, and removes it from the address bar. Names from imports are escaped before they reach the page.

Yahoo is contacted only after the person connects it: `app.yahoo` uses the official read-only API with a token kept in a private file. There is no page scraping, session access or account change.

Migration 0002 adds `agent_run`. Each record preserves the original question, report, setup, workflow version and nullable foreign key to an immutable import snapshot. The execution scope is captured before inference, so a later configuration change cannot reassign a report to another league. History is append-only through the API. Listing returns summaries; detail includes private evidence and requires the same local authorization.
