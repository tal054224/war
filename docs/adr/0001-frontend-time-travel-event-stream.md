# Frontend is a time-travel view over a unified event stream

## Context

The frontend needs real-time visibility of the simulation (unit movement, combat), a scrubbable timeline to investigate past ticks, transparency into what each agent thinks, and ultimately full visibility of the database. Today the WebSocket only broadcasts a coarse `full_state` snapshot after a manual tick (and not at all during the auto-loop), the DB mutates in place with no history, and most tables are never exposed to the UI.

## Decision

1. **`tick_log` is the single canonical event stream.** Every meaningful thing that happens is an `Event` row. The backend broadcasts each event over the WebSocket the moment it is written, so a tick visibly unfolds phase-by-phase. The same event data powers both the live view and the timeline replay.

2. **World history via per-tick snapshots.** At each tick the full world state (units, sectors, factions, orders) is snapshotted into history. Scrubbing the timeline to a tick loads that snapshot; the events within the tick animate on top. We chose snapshots over full event-sourcing for robustness and simplicity, accepting extra storage.

3. **The frontend is a time-travel client.** The `Timeline` scrub position is the single source of truth for what every panel renders — panels show the world "as of" that point. When live, new events auto-follow only at the live edge; if the user has scrubbed into the past, they stay pinned with a "jump to latest" affordance.

4. **Two layers: spectator + god-mode.** A clean spectator view by default; a `god-mode` toggle reveals full DB transparency, including the exact prompt + raw LLM response persisted per agent per tick, and a raw DB explorer for any table.

## Consequences

- New history tables (per-tick world snapshots) and persistence of raw LLM prompts/responses are required; schema grows, and a rewrite of parts of the backend is acceptable to support this.
- The frontend must handle a live-growing partial tick and reconstruct panel state from the scrub position, implying a client-side time-travel store rather than ad-hoc component fetches.
