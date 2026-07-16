/**
 * timeTravelStore — pure, framework-agnostic time-travel store over the event
 * stream (per ADR 0001). It is the single source of truth for what every panel
 * renders: the map, agent inspector, orders, combat log and raw explorer are all
 * pure readers of the world derived here.
 *
 * The store hydrates from an initial snapshot + event backlog, then ingests live
 * Events. World state is derived by folding the events up to the current scrub
 * position onto the snapshot. When live, new events auto-follow at the live edge;
 * once scrubbed into the past the position stays pinned until "jump to latest".
 */

export function createTimeTravelState() {
  return {
    snapshot: null,
    events: [],
    // scrub === null means "live edge": always derive the latest world.
    scrub: null,
  };
}

export function reduceTimeTravel(state, action) {
  switch (action.type) {
    case 'HYDRATE': {
      return {
        ...state,
        snapshot: action.snapshot ?? null,
        events: [...(action.events ?? [])],
        scrub: null,
      };
    }
    case 'EVENT': {
      if (!action.event) return state;
      return { ...state, events: [...state.events, action.event] };
    }
    case 'SCRUB_TO': {
      const index = Math.max(0, Math.min(action.index ?? 0, state.events.length));
      return { ...state, scrub: index };
    }
    case 'SCRUB_TO_TICK': {
      return { ...state, scrub: eventsThroughTick(state.events, action.tick) };
    }
    case 'STEP_TICK': {
      const { firstTick, lastTick } = tickBounds(state);
      const target = Math.max(
        firstTick,
        Math.min(lastTick, scrubTick(state) + (action.delta ?? 0))
      );
      return { ...state, scrub: eventsThroughTick(state.events, target) };
    }
    case 'STEP_EVENT': {
      const current = state.scrub === null ? state.events.length : state.scrub;
      const next = current + (action.delta ?? 0);
      if (next >= state.events.length) return { ...state, scrub: null };
      return { ...state, scrub: Math.max(0, next) };
    }
    case 'JUMP_TO_LATEST': {
      return { ...state, scrub: null };
    }
    default:
      return state;
  }
}

export function isLive(state) {
  return state.scrub === null;
}

/**
 * Number of events at or before `tick` — i.e. the scrub index that yields the
 * end-of-tick world. Events are recorded in tick order, so this is a count.
 */
function eventsThroughTick(events, tick) {
  let count = 0;
  for (const event of events) {
    if (typeof event.tick === 'number' && event.tick <= tick) count += 1;
  }
  return count;
}

/**
 * The tick range covered by the timeline. `firstTick` is the earliest tick the
 * timeline can scrub to — the first event's tick, or the snapshot's tick when
 * there are no events. In production the store hydrates from the *current* world
 * snapshot (a late tick), so the snapshot tick must NOT floor the range, or the
 * slider couldn't scrub back before it. `lastTick` is the latest of the snapshot
 * tick and the last event's tick.
 */
export function tickBounds(state) {
  const snapshotTick = state.snapshot?.tick ?? 0;
  let firstTick = null;
  let lastTick = snapshotTick;
  for (const event of state.events) {
    if (typeof event.tick !== 'number') continue;
    if (firstTick === null || event.tick < firstTick) firstTick = event.tick;
    if (event.tick > lastTick) lastTick = event.tick;
  }
  if (firstTick === null) firstTick = snapshotTick;
  else firstTick = Math.min(firstTick, snapshotTick);
  return { firstTick, lastTick };
}

/**
 * The tick shown at the current scrub position: the tick of the last applied
 * event, or the snapshot's tick when no events are applied.
 */
export function scrubTick(state) {
  const applied = state.scrub === null
    ? state.events.length
    : Math.max(0, Math.min(state.scrub, state.events.length));
  for (let i = applied - 1; i >= 0; i -= 1) {
    if (typeof state.events[i].tick === 'number') return state.events[i].tick;
  }
  return state.snapshot?.tick ?? 0;
}

/**
 * Effective number of events applied at the current scrub position.
 * Live edge applies the whole stream; a pinned position applies a prefix.
 */
function appliedCount(state) {
  if (state.scrub === null) return state.events.length;
  return Math.max(0, Math.min(state.scrub, state.events.length));
}

/**
 * Derive the world state as of the current scrub position by folding the
 * applied events onto the hydrated snapshot. Pure: never mutates the snapshot.
 */
export function deriveWorld(state) {
  const snap = state.snapshot ?? {};
  const units = (snap.units ?? []).map((u) => ({ ...u }));
  const sectors = (snap.sectors ?? []).map((s) => ({ ...s }));
  const factions = (snap.factions ?? []).map((f) => ({ ...f }));

  const unitById = new Map(units.map((u) => [u.unit_id, u]));
  const sectorById = new Map(sectors.map((s) => [s.sector_id, s]));

  const applied = state.events.slice(0, appliedCount(state));
  let tick = snap.tick ?? 0;
  const combats = [];

  for (const event of applied) {
    if (typeof event.tick === 'number') tick = event.tick;

    if (event.event_type === 'unit_moved') {
      const unit = unitById.get(event.detail?.unit_id);
      if (unit) unit.current_sector_id = event.detail.to;
    } else if (event.event_type === 'sector_captured') {
      const sector = sectorById.get(event.detail?.sector_id);
      if (sector) sector.controlling_faction_id = event.detail.to;
    } else if (event.event_type === 'combat_result') {
      combats.push({ tick: event.tick, ...event.detail });
    }
  }

  return { tick, units, sectors, factions, combats };
}

/**
 * Reconstruct a single tick's world from *its own* snapshot plus that tick's
 * Events (per ADR 0001 / issue #4). The snapshot is the world at the start of
 * the tick; the events animate on top. This lets the timeline jump to an
 * arbitrary past tick without folding the entire event stream from tick 0.
 *
 * Pure: never mutates the passed-in snapshot. Pass `upTo` to apply only a prefix
 * of the tick's events (within-tick scrubbing); omit it for the end-of-tick world.
 */
export function reconstructTick(snapshot, events, upTo) {
  let state = reduceTimeTravel(createTimeTravelState(), {
    type: 'HYDRATE',
    snapshot,
    events: events ?? [],
  });
  if (upTo != null) {
    state = reduceTimeTravel(state, { type: 'SCRUB_TO', index: upTo });
  }
  return deriveWorld(state);
}
