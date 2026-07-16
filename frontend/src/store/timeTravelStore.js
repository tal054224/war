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
