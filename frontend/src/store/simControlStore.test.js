import { describe, it, expect } from 'vitest';
import {
  createControlState,
  reduceControl,
} from './simControlStore';

describe('simControlStore — optimistic controls', () => {
  it('starting the sim optimistically shows running with the chosen interval', () => {
    const state = createControlState({ status: 'paused', interval: 30 });

    const next = reduceControl(state, {
      type: 'CONTROL_REQUESTED',
      control: 'start',
      interval: 60,
    });

    expect(next.status).toBe('running');
    expect(next.interval).toBe(60);
    expect(next.pending).toBe('start');
  });

  it('an authoritative running message clears the pending flag and confirms state', () => {
    const started = reduceControl(
      createControlState({ status: 'paused', interval: 30 }),
      { type: 'CONTROL_REQUESTED', control: 'start', interval: 60 }
    );

    const next = reduceControl(started, {
      type: 'AUTHORITATIVE',
      status: 'running',
      interval: 60,
    });

    expect(next.status).toBe('running');
    expect(next.interval).toBe(60);
    expect(next.pending).toBeNull();
    expect(next.confirmed).toEqual({ status: 'running', interval: 60 });
  });

  it('stopping the sim optimistically shows paused', () => {
    const running = createControlState({ status: 'running', interval: 30 });

    const next = reduceControl(running, {
      type: 'CONTROL_REQUESTED',
      control: 'stop',
    });

    expect(next.status).toBe('paused');
    expect(next.pending).toBe('stop');
  });

  it('a failed control rolls back to the last authoritative state', () => {
    const running = createControlState({ status: 'running', interval: 30 });
    const stopping = reduceControl(running, {
      type: 'CONTROL_REQUESTED',
      control: 'stop',
    });

    const next = reduceControl(stopping, {
      type: 'CONTROL_FAILED',
      control: 'stop',
    });

    // Rolled back to the confirmed running state, pending cleared.
    expect(next.status).toBe('running');
    expect(next.interval).toBe(30);
    expect(next.pending).toBeNull();
  });

  it('changing the interval is optimistic', () => {
    const running = createControlState({ status: 'running', interval: 30 });

    const next = reduceControl(running, {
      type: 'CONTROL_REQUESTED',
      control: 'interval',
      interval: 120,
    });

    expect(next.interval).toBe(120);
    expect(next.status).toBe('running');
    expect(next.pending).toBe('interval');
  });

  it('stepping is optimistic and leaves the sim paused', () => {
    const paused = createControlState({ status: 'paused', interval: 30 });

    const next = reduceControl(paused, {
      type: 'CONTROL_REQUESTED',
      control: 'step',
    });

    expect(next.status).toBe('paused');
    expect(next.pending).toBe('step');
  });

  it('tracks true WebSocket connection health', () => {
    const state = createControlState();

    const connected = reduceControl(state, {
      type: 'CONNECTION_CHANGED',
      connected: true,
    });
    expect(connected.connected).toBe(true);

    const dropped = reduceControl(connected, {
      type: 'CONNECTION_CHANGED',
      connected: false,
    });
    expect(dropped.connected).toBe(false);
  });

  it('an authoritative message overrides an optimistic guess that was wrong', () => {
    // User clicked start (optimistic running) but the server rejected it and
    // reports still-paused. Authoritative truth wins.
    const optimistic = reduceControl(
      createControlState({ status: 'paused', interval: 30 }),
      { type: 'CONTROL_REQUESTED', control: 'start', interval: 60 }
    );

    const next = reduceControl(optimistic, {
      type: 'AUTHORITATIVE',
      status: 'paused',
    });

    expect(next.status).toBe('paused');
    expect(next.pending).toBeNull();
    expect(next.confirmed.status).toBe('paused');
  });
});
