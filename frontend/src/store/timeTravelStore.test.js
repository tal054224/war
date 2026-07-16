import { describe, it, expect } from 'vitest';
import {
  createTimeTravelState,
  reduceTimeTravel,
  deriveWorld,
  reconstructTick,
  isLive,
  tickBounds,
  scrubTick,
} from './timeTravelStore';

const snapshot = {
  tick: 0,
  status: 'paused',
  factions: [{ faction_id: 'blue', national_morale: 100 }],
  sectors: [
    { sector_id: 'home', controlling_faction_id: 'blue' },
    { sector_id: 'east', controlling_faction_id: 'red' },
  ],
  units: [{ unit_id: 'u1', faction_id: 'blue', current_sector_id: 'home' }],
};

function hydrated(events = []) {
  return reduceTimeTravel(createTimeTravelState(), {
    type: 'HYDRATE',
    snapshot,
    events,
  });
}

describe('timeTravelStore — deriving world from the event stream', () => {
  it('with no events, derives the hydrated snapshot world', () => {
    const world = deriveWorld(hydrated());
    expect(world.units.find((u) => u.unit_id === 'u1').current_sector_id).toBe('home');
    expect(world.tick).toBe(0);
  });

  it('a unit_moved event moves the unit to its destination sector', () => {
    const state = reduceTimeTravel(hydrated(), {
      type: 'EVENT',
      event: {
        tick: 1,
        phase: 'resolve',
        event_type: 'unit_moved',
        detail: { unit_id: 'u1', from: 'home', to: 'east' },
      },
    });

    const world = deriveWorld(state);
    expect(world.units.find((u) => u.unit_id === 'u1').current_sector_id).toBe('east');
    expect(world.tick).toBe(1);
  });

  it('does not mutate the hydrated snapshot when deriving', () => {
    const state = reduceTimeTravel(hydrated(), {
      type: 'EVENT',
      event: {
        tick: 1,
        event_type: 'unit_moved',
        detail: { unit_id: 'u1', from: 'home', to: 'east' },
      },
    });
    deriveWorld(state);
    expect(snapshot.units[0].current_sector_id).toBe('home');
  });

  it('a sector_captured event flips sector control', () => {
    const state = reduceTimeTravel(hydrated(), {
      type: 'EVENT',
      event: {
        tick: 1,
        phase: 'resolve',
        event_type: 'sector_captured',
        detail: { sector_id: 'east', from: 'red', to: 'blue' },
      },
    });

    const world = deriveWorld(state);
    expect(world.sectors.find((s) => s.sector_id === 'east').controlling_faction_id).toBe('blue');
  });

  it('a combat_result event surfaces a combat marker for the map', () => {
    const state = reduceTimeTravel(hydrated(), {
      type: 'EVENT',
      event: {
        tick: 2,
        phase: 'resolve',
        event_type: 'combat_result',
        detail: { sector_id: 'east', faction_a: 'blue', faction_b: 'red', result: 'combat' },
      },
    });

    const world = deriveWorld(state);
    expect(world.combats).toHaveLength(1);
    expect(world.combats[0].sector_id).toBe('east');
    expect(world.combats[0].tick).toBe(2);
  });
});

describe('timeTravelStore — scrubbing and live-edge follow', () => {
  const moveEast = {
    tick: 1,
    event_type: 'unit_moved',
    detail: { unit_id: 'u1', from: 'home', to: 'east' },
  };
  const moveBack = {
    tick: 2,
    event_type: 'unit_moved',
    detail: { unit_id: 'u1', from: 'east', to: 'home' },
  };

  it('scrubbing to a past position derives the world as of that point', () => {
    const state = reduceTimeTravel(
      reduceTimeTravel(createTimeTravelState(), {
        type: 'HYDRATE',
        snapshot,
        events: [moveEast, moveBack],
      }),
      { type: 'SCRUB_TO', index: 1 }
    );

    const world = deriveWorld(state);
    expect(world.units.find((u) => u.unit_id === 'u1').current_sector_id).toBe('east');
    expect(isLive(state)).toBe(false);
  });

  it('at the live edge, a new event auto-follows into the derived world', () => {
    let state = reduceTimeTravel(createTimeTravelState(), {
      type: 'HYDRATE',
      snapshot,
      events: [],
    });
    state = reduceTimeTravel(state, { type: 'EVENT', event: moveEast });

    expect(isLive(state)).toBe(true);
    expect(deriveWorld(state).units[0].current_sector_id).toBe('east');
  });

  it('when pinned in the past, new live events do not move the derived world', () => {
    let state = reduceTimeTravel(createTimeTravelState(), {
      type: 'HYDRATE',
      snapshot,
      events: [moveEast],
    });
    state = reduceTimeTravel(state, { type: 'SCRUB_TO', index: 0 });
    state = reduceTimeTravel(state, { type: 'EVENT', event: moveBack });

    // Pinned before any moves: unit stays home even as new events arrive.
    expect(deriveWorld(state).units[0].current_sector_id).toBe('home');
    expect(isLive(state)).toBe(false);
  });

  it('jump-to-latest returns to the live edge and shows the newest world', () => {
    let state = reduceTimeTravel(createTimeTravelState(), {
      type: 'HYDRATE',
      snapshot,
      events: [moveEast, moveBack],
    });
    state = reduceTimeTravel(state, { type: 'SCRUB_TO', index: 0 });
    state = reduceTimeTravel(state, { type: 'JUMP_TO_LATEST' });

    expect(isLive(state)).toBe(true);
    expect(deriveWorld(state).units[0].current_sector_id).toBe('home');
  });
});

describe('timeTravelStore — reconstructing a tick from its own snapshot', () => {
  // Per issue #4: the store can hydrate any past tick from its snapshot, then
  // apply that tick's Events on top — no need to fold from tick 0.
  const startSnapshot = {
    tick: 4, // world at the start of the reconstructed tick (end of tick 4)
    factions: [{ faction_id: 'blue', national_morale: 70 }],
    sectors: [
      { sector_id: 'home', controlling_faction_id: 'blue' },
      { sector_id: 'east', controlling_faction_id: 'red' },
    ],
    units: [{ unit_id: 'u1', faction_id: 'blue', current_sector_id: 'home' }],
  };
  const tickEvents = [
    {
      tick: 5,
      phase: 'resolve',
      event_type: 'unit_moved',
      detail: { unit_id: 'u1', from: 'home', to: 'east' },
    },
    {
      tick: 5,
      phase: 'resolve',
      event_type: 'sector_captured',
      detail: { sector_id: 'east', from: 'red', to: 'blue' },
    },
  ];

  it('applies the whole tick, reconstructing the end-of-tick world', () => {
    const world = reconstructTick(startSnapshot, tickEvents);
    expect(world.units.find((u) => u.unit_id === 'u1').current_sector_id).toBe('east');
    expect(world.sectors.find((s) => s.sector_id === 'east').controlling_faction_id).toBe('blue');
    expect(world.tick).toBe(5);
  });

  it('with upTo, reconstructs a partial world mid-tick (within-tick scrub)', () => {
    const world = reconstructTick(startSnapshot, tickEvents, 1);
    // Only the first event (move) applied; capture has not happened yet.
    expect(world.units.find((u) => u.unit_id === 'u1').current_sector_id).toBe('east');
    expect(world.sectors.find((s) => s.sector_id === 'east').controlling_faction_id).toBe('red');
  });

  it('does not mutate the passed-in snapshot', () => {
    reconstructTick(startSnapshot, tickEvents);
    expect(startSnapshot.units[0].current_sector_id).toBe('home');
    expect(startSnapshot.sectors.find((s) => s.sector_id === 'east').controlling_faction_id).toBe('red');
  });
});

describe('timeTravelStore — tick-based navigation and replay (slice 4)', () => {
  // A war spanning ticks 1 and 2 (snapshot is the tick-0 world).
  const events = [
    { tick: 1, event_type: 'unit_moved', detail: { unit_id: 'u1', from: 'home', to: 'east' } },
    { tick: 2, event_type: 'sector_captured', detail: { sector_id: 'east', from: 'red', to: 'blue' } },
    { tick: 2, event_type: 'unit_moved', detail: { unit_id: 'u1', from: 'east', to: 'home' } },
  ];

  function war(evts = events) {
    return reduceTimeTravel(createTimeTravelState(), {
      type: 'HYDRATE',
      snapshot,
      events: evts,
    });
  }

  it('SCRUB_TO_TICK pins the world to the end-of-tick state', () => {
    const state = reduceTimeTravel(war(), { type: 'SCRUB_TO_TICK', tick: 1 });

    // End of tick 1: the move happened, the capture (tick 2) has not.
    const world = deriveWorld(state);
    expect(world.units.find((u) => u.unit_id === 'u1').current_sector_id).toBe('east');
    expect(world.sectors.find((s) => s.sector_id === 'east').controlling_faction_id).toBe('red');
    expect(isLive(state)).toBe(false);
  });
});

describe('timeTravelStore — tick bounds and current tick (slice 4)', () => {
  const events = [
    { tick: 1, event_type: 'unit_moved', detail: { unit_id: 'u1', from: 'home', to: 'east' } },
    { tick: 2, event_type: 'unit_moved', detail: { unit_id: 'u1', from: 'east', to: 'home' } },
  ];
  const war = () =>
    reduceTimeTravel(createTimeTravelState(), { type: 'HYDRATE', snapshot, events });

  it('tickBounds spans the snapshot tick through the last event tick', () => {
    expect(tickBounds(war())).toEqual({ firstTick: 0, lastTick: 2 });
  });

  it('tickBounds with no events is a single point at the snapshot tick', () => {
    const state = reduceTimeTravel(createTimeTravelState(), {
      type: 'HYDRATE',
      snapshot,
      events: [],
    });
    expect(tickBounds(state)).toEqual({ firstTick: 0, lastTick: 0 });
  });

  it('tickBounds starts at the earliest event tick even when the snapshot is a later (live) tick', () => {
    // In production the store hydrates from the *current* world snapshot, whose
    // tick is the latest — but the timeline must still scrub back to the war's
    // first event, not stop at the snapshot tick.
    const liveSnapshot = { ...snapshot, tick: 5 };
    const state = reduceTimeTravel(createTimeTravelState(), {
      type: 'HYDRATE',
      snapshot: liveSnapshot,
      events,
    });
    expect(tickBounds(state)).toEqual({ firstTick: 1, lastTick: 5 });
  });
});

describe('timeTravelStore — scrubTick reports the current tick (slice 4)', () => {
  const events = [
    { tick: 1, event_type: 'unit_moved', detail: { unit_id: 'u1', from: 'home', to: 'east' } },
    { tick: 2, event_type: 'unit_moved', detail: { unit_id: 'u1', from: 'east', to: 'home' } },
  ];
  const war = () =>
    reduceTimeTravel(createTimeTravelState(), { type: 'HYDRATE', snapshot, events });

  it('at the live edge, scrubTick is the last tick', () => {
    expect(scrubTick(war())).toBe(2);
  });

  it('pinned to a past tick, scrubTick is that tick', () => {
    const state = reduceTimeTravel(war(), { type: 'SCRUB_TO_TICK', tick: 1 });
    expect(scrubTick(state)).toBe(1);
  });

  it('pinned before any events, scrubTick is the snapshot tick', () => {
    const state = reduceTimeTravel(war(), { type: 'SCRUB_TO', index: 0 });
    expect(scrubTick(state)).toBe(0);
  });
});

describe('timeTravelStore — STEP_TICK replay control (slice 4)', () => {
  const events = [
    { tick: 1, event_type: 'unit_moved', detail: { unit_id: 'u1', from: 'home', to: 'east' } },
    { tick: 2, event_type: 'unit_moved', detail: { unit_id: 'u1', from: 'east', to: 'home' } },
    { tick: 3, event_type: 'unit_moved', detail: { unit_id: 'u1', from: 'home', to: 'east' } },
  ];
  const war = () =>
    reduceTimeTravel(createTimeTravelState(), { type: 'HYDRATE', snapshot, events });

  it('stepping back one tick from live pins to the previous tick', () => {
    const state = reduceTimeTravel(war(), { type: 'STEP_TICK', delta: -1 });
    expect(scrubTick(state)).toBe(2);
    expect(isLive(state)).toBe(false);
  });

  it('stepping forward one tick advances to the next tick', () => {
    let state = reduceTimeTravel(war(), { type: 'SCRUB_TO_TICK', tick: 1 });
    state = reduceTimeTravel(state, { type: 'STEP_TICK', delta: 1 });
    expect(scrubTick(state)).toBe(2);
  });

  it('stepping back never goes before the first tick', () => {
    let state = reduceTimeTravel(war(), { type: 'SCRUB_TO_TICK', tick: 0 });
    state = reduceTimeTravel(state, { type: 'STEP_TICK', delta: -1 });
    expect(scrubTick(state)).toBe(0);
  });

  it('stepping forward past the last tick clamps, pinned at the last tick', () => {
    const state = reduceTimeTravel(war(), { type: 'STEP_TICK', delta: 1 });
    expect(scrubTick(state)).toBe(3);
    expect(isLive(state)).toBe(false);
  });
});

describe('timeTravelStore — STEP_EVENT within-tick play animation (slice 4)', () => {
  // Tick 1 has two events; playing should reveal them one at a time.
  const events = [
    { tick: 1, event_type: 'unit_moved', detail: { unit_id: 'u1', from: 'home', to: 'east' } },
    { tick: 1, event_type: 'sector_captured', detail: { sector_id: 'east', from: 'red', to: 'blue' } },
  ];
  const war = () =>
    reduceTimeTravel(createTimeTravelState(), { type: 'HYDRATE', snapshot, events });

  it('from a pinned start, STEP_EVENT reveals one more event', () => {
    let state = reduceTimeTravel(war(), { type: 'SCRUB_TO', index: 0 });
    state = reduceTimeTravel(state, { type: 'STEP_EVENT', delta: 1 });

    const world = deriveWorld(state);
    expect(world.units.find((u) => u.unit_id === 'u1').current_sector_id).toBe('east');
    // The second event (capture) has not been revealed yet.
    expect(world.sectors.find((s) => s.sector_id === 'east').controlling_faction_id).toBe('red');
  });

  it('stepping an event past the last event returns to the live edge (auto-follow)', () => {
    let state = reduceTimeTravel(war(), { type: 'SCRUB_TO', index: 1 });
    state = reduceTimeTravel(state, { type: 'STEP_EVENT', delta: 1 });
    expect(isLive(state)).toBe(true);
  });

  it('stepping an event back from live edge pins just before the last event', () => {
    const state = reduceTimeTravel(war(), { type: 'STEP_EVENT', delta: -1 });
    expect(isLive(state)).toBe(false);
    expect(state.scrub).toBe(1);
  });
});
