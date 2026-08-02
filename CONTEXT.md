# War Simulation

An LLM-agent war simulation: autonomous agents (a chain of command per faction) fight a turn-based ("tick") war on a sector map. This document is the shared glossary for the project.

## Language

**Tick**:
One full step of the simulation. Advancing a tick runs six phases in order: observe, diplomacy, plan, commit, resolve, reflect. Displayed to users as "Day N".
_Avoid_: Turn, round, day (in code)

**Phase**:
One of the six stages within a tick (observe, diplomacy, plan, commit, resolve, reflect).

**Event**:
A single thing that happened during a phase, recorded as a row in `tick_log` (e.g. an observation injected, a directive issued, an order placed, a combat result, a reflection generated). The canonical unit of the event stream.

**Event Stream**:
The ordered sequence of all events (`tick_log`), treated as the single source of truth for both the live view and the timeline. The frontend consumes it live over WebSocket and replays the same data when scrubbing history.
_Avoid_: Feed, log (when referring to the canonical stream)

**Timeline**:
The scrubbable frontend control that replays the simulation. Scrubbing to a point in the event stream drives every other panel to show the world state as of that point (time-travel).
_Avoid_: History bar, scrubber

**God-mode**:
The frontend toggle that reveals full DB transparency (secret intel, agent memories, orders, raw event detail) on top of the clean spectator view.
_Avoid_: Debug mode, admin view

**Agent**:
An LLM persona in the chain of command (pm > general > battalion_cmdr) with memories, a clearance level, and a system prompt.

**Order**:
A time-delayed action a unit is executing (move/attack/defend/retreat), counting down `ticks_remaining`. Lives in `active_orders`.

**Diplomatic Exchange**:
A bounded, alternating PM↔PM conversation that runs during the diplomacy phase (Phase 2), before agents' plan phase. Triggered when a PM's `accept_talks` call from the previous tick is detected. The exchange completes within a single tick; either PM may end it at any time. Any agreement reached is purely non-binding narrative — either side may honor or betray it in future ticks.
_Avoid_: Negotiation round, talk round (use "diplomatic exchange")
