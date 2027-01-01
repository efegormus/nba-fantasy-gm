# Roadmap

## Product focus

A personal agentic Fantasy GM built around waiver/add-drop analysis, mutually beneficial trade analysis, and news/injury evidence. No ML training project. A browser extension is optional and outside the core roadmap.

## Implemented

- Local configuration, SQLite snapshots and migration
- Default Yahoo league 210163 and configurable league setup
- Real/demo isolation, manual import preview/validation/confirmation
- Nine-category descriptive totals
- Player projections from daily box scores and the schedule, tuned on 2025-26 and checked on 2026-27
- Coach's advice: one move for every category that is still close
- Coach's trades for the weakest categories, with the need of the other team
- Strategy: give up as many as two categories, and see what that costs compared with staying balanced
- Website in four sections that opens with the score of the week and the best move, made for phone and desktop
- League view: places in every category, final table, playoffs and title chances
- A designed website on the same API, started with one click
- A reminder to change the opponent when a new week begins
- This week's two teams typed on the website
- Yahoo sign-in that reads the whole league, its rules, the opponent and reported injuries. Waits for Yahoo's approval
- Players marked by hand as out, out until a date, or playing
- Pickups against this week's opponent, including what was already played
- Win chances per category for each roster, and waiver/trade ranking by expected categories won
- Read-only GM tools: provisional add/drop comparison, one-for-one mutual trade heuristic, imported-news evidence
- Position/bench/injury-slot matching with feasible/unknown/infeasible outcomes and current-period acquisition checks
- Typed news follow-ups with recency, verification, conflict and snapshot-time checks
- Bounded optional Ollama tool-selection loop with deterministic fallback
- GM Workspace with readable move alternatives, execution trace and report download
- Joint decision review with shared-player conflict flags, deduplicated input checks and news evidence links
- Durable analysis history preserving original snapshot, settings, goal and workflow version, isolated by league/mode

## Next

1. The user confirmed the three guiding principles: waiver/add-drop, mutually beneficial trades, and news/injury analysis. Refine their evaluation quality.
2. Suggest two or three moves that work together within the weekly limit, and say on which day to make them.
3. Forecast the playoffs while they are played.
4. Extend existing roster/acquisition checks to pending transactions, trade restrictions, schedule locks and machine-readable waiver rules.
5. Add authorized news refresh and evidence for replacement/rotation opportunities beyond the existing typed-report follow-ups.
6. Improve strategy customization, punt choices, combined-plan feasibility beyond existing shared-player conflict flags, and trade candidate quality.
7. Build reviewable multi-step plans and scoped conversational memory on the persisted run/evidence archive.
8. Move league rules from the Streamlit dashboard to the website.
9. Add optional scheduling and deduplicated notifications only after decision quality is validated.

## Not claimed

The current optional local model integration is a bounded tool selector, not a fully autonomous GM. Win chances assume that every rostered game counts, so a matchup can differ from Yahoo's score, which only counts players in the lineup. No live-news connection or end-to-end local-model run has been verified. Yahoo transactions remain manual.
