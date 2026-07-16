import { describe, it, expect } from 'vitest';
import {
  createTimeTravelState,
  reduceTimeTravel,
  deriveWorld,
  reconstructTick,
  isLive,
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
