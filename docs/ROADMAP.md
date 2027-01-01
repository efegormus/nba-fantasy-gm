# Roadmap

## Product focus

A personal agentic Fantasy GM built around waiver/add-drop analysis, mutually beneficial trade analysis, and news/injury evidence. No ML training project. A browser extension is optional and outside the core roadmap.

## Implemented

- Local configuration, SQLite snapshots and migration
- Default Yahoo league 210163 and configurable league setup
- Real/demo isolation, manual import preview/validation/confirmation
- Nine-category descriptive totals
- Player projections from daily box scores and the schedule, tuned on 2025-26 and checked on 2026-27
- A designed website, the coach's board, on the same API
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
2. Use this week's actual opponent and the games already played in the matchup, instead of an average opponent over the next 7 days.
3. Extend existing roster/acquisition checks to pending transactions, trade restrictions, schedule locks and machine-readable waiver rules.
4. Add authorized news refresh and evidence for replacement/rotation opportunities beyond the existing typed-report follow-ups.
5. Improve strategy customization, punt choices, combined-plan feasibility beyond existing shared-player conflict flags, and trade candidate quality.
6. Build reviewable multi-step plans and scoped conversational memory on the persisted run/evidence archive.
7. Move league setup and roster import from the Streamlit dashboard to the website.
8. Evaluate a locally installed tool-capable model on real user goals; improve planning without letting models invent numerical evidence.
9. Add optional scheduling and deduplicated notifications only after decision quality is validated.

## Not claimed

The current optional local model integration is a bounded tool selector, not a fully autonomous GM. Win chances assume that every rostered game counts and that the opponent is an average of the league, not this week's actual opponent. No live-news connection or end-to-end local-model run has been verified. Yahoo transactions remain manual.
