# ADR 0002: Decouple plan phase into a concurrent agent-step

- **Status:** Accepted
- **Date:** 2026-07-21
- **Supersedes:** None
- **Related:** PRD #15, issue #18

## Context

The previous plan phase enforced a hardcoded tiered order (PM -> General ->
Battalion). That ordering tightly coupled command flow to orchestration and made
new roles harder to introduce.

Inter-agent communication is now inbox-based. Keeping tiered orchestration on
top of inbox messaging would still preserve hidden sequencing constraints.

## Decision

1. Run every loaded `Agent` exactly once per tick as one concurrent plan step.
2. Remove orchestrator-level role-tier ordering from the plan phase.
3. Treat command propagation as inbox-delivered, one hop per tick:
   - messages published at tick `T` are visible starting at `T+1`.
4. Preserve the deterministic `Tick` world clock and keep resolve/snapshot/event
   stream semantics unchanged (ADR 0001 remains in force).

## Consequences

- **Positive:** Agent composition is decoupled from a fixed role pipeline; new
  roles can participate in the same step without orchestration rewiring.
- **Behavior change:** Chain-of-command latency is explicit and multi-tick.
- **Trade-off:** Top-down directives are no longer same-tick.

