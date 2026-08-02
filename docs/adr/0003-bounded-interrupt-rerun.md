# Bounded interrupt rerun between plan and commit

## Context

`push_intel(..., priority=True)` (and `_send_inbox_message(..., priority=True)`) sets
`is_priority = true` on an `intelligence_reports` row and renders a `| PRIORITY: urgent`
label in the formatted inbox, but has no delivery effect. Two facts defeat urgency:

1. The concurrent plan step (`_phase_plan`) reads each agent's inbox with
   `max_tick = current_tick - 1` (one-hop-per-tick per ADR 0002), so a priority
   message posted at tick `T` is first *visible* at `T+1` — exactly like a normal
   message.
2. Within a normal read, priority items were not surfaced first (`_fetch_inbox_messages`
   previously ordered only by `tick_published DESC, report_id DESC`).

PRD #15 user story 15 states: *"As an intel officer, I want to push an urgent finding
into chosen inboxes flagged as priority, **so that it is waiting for the recipient
when they next act**."* That intent was unmet.

A key invariant makes the fix tractable: in `_phase_plan`, every agent reads its inbox
with `max_tick = T-1`, so **no agent ever sees a tick-`T` message during plan**. A
priority message posted at tick `T` is *guaranteed* unseen by its recipient during that
tick's plan step. This collapses the "was the recipient already awake?" question: a
single post-plan interrupt sweep is always correct and sufficient.

## Decision

**Part A — priority read-ordering (always-on).**
`_fetch_inbox_messages` now orders results by `is_priority DESC, tick_published DESC,
report_id DESC` so priority mail is always read first in every normal inbox read.

**Part B — bounded interrupt rerun (same-tick teeth).**
A new orchestrator sub-phase `_phase_interrupt(tick)` runs **after `_phase_plan`** and
**before `_phase_commit`** in `advance_tick`.

Flow of `_phase_interrupt(tick)`:

1. Query `intelligence_reports` for rows where `is_priority = true`,
   `tick_published = tick`, `target_agent_id IS NOT NULL`, and
   `target_agent_id != sender_agent_id`. Collect the set of distinct
   `target_agent_id` values that are currently loaded agents.
2. If that set is empty → return `{}` (no-op; the common case).
3. For **each** targeted recipient, rerun it **exactly once**, concurrently
   (`asyncio.gather`), with its urgent same-tick mail injected into the briefing via
   a new helper `_fetch_urgent_same_tick_messages`. The interrupt briefing prepends
   an explicit `[URGENT INTERRUPT]` banner to the normal plan context.
4. Emit `interrupt_triggered` and `agent_reran` events under phase `"interrupt"`.
5. Persist the rerun's prompt + response via `_persist_reasoning`. Because
   `agent_reasoning` has PK `(agent_id, tick)`, the rerun **overwrites** that
   tick's reasoning with the post-interrupt (final) decision. The full audit trail
   (original plan response + `interrupt_triggered` event + `agent_reran` event +
   rerun response) remains visible in the `tick_log` event stream.

**Boundedness (no livelock):** the sweep runs **once, non-recursively**. Urgent
messages produced *during* an interrupt rerun are NOT swept again in the same tick —
they follow normal one-hop delivery (visible next tick). Worst case is at most **one
extra run per agent per tick**. The `Tick` remains the world clock.

## Consequences

- **Priority intel can change same-tick actions.** An urgent finding pushed at tick `T`
  triggers a rerun of the recipient before commit, so any new or revised orders it
  issues still resolve that same tick.
- **At most one extra run per agent per tick.** The sweep is non-recursive; there is
  no livelock risk. Cost overhead only occurs when a priority message is actually sent.
- **World clock preserved.** The `Tick` remains the deterministic world clock;
  `_phase_interrupt` is a bounded sub-phase between plan and commit, not a new top-level
  timing concept.
- **Reasoning is overwritten.** The `agent_reasoning` row for a rerun agent is replaced
  by the post-interrupt (final) decision. The original plan response is still visible as
  an `agent_response` event in `tick_log`.
- **ADR 0002 (one-hop-per-tick) stands unchanged** for non-priority mail. Only
  priority same-tick messages receive the interrupt treatment.
- **No per-agent wake tracking needed.** Because every agent reads inbox with
  `max_tick = T-1` during plan, the post-plan sweep is always correct: a single sweep
  is both necessary and sufficient.
