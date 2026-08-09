import { describe, it, expect } from 'vitest';
import {
  deriveCombatLog,
  deriveOrdersQueue,
  deriveIntelReports,
  deriveDiplomacyTranscripts,
  deriveRawTable,
} from './godModeStore';

const events = [
  { log_id: 1, tick: 1, event_type: 'order_placed', detail: { unit_id: 'u1' } },
  { log_id: 2, tick: 1, event_type: 'combat_result', detail: { sector: 'North', summary: 'blue wins' } },
  { log_id: 3, tick: 2, event_type: 'unit_moved', detail: { unit_id: 'u2' } },
  { log_id: 4, tick: 3, event_type: 'combat_result', detail: { sector: 'South', summary: 'red wins' } },
];

describe('deriveCombatLog — every combat result up to the scrub tick', () => {
  it('includes only combat_result events at or before the scrub tick, newest first', () => {
    const log = deriveCombatLog(events, 3);
    expect(log.map((c) => c.sector)).toEqual(['South', 'North']);
    expect(log[0].tick).toBe(3);
  });

  it('excludes combats after the scrub tick', () => {
    const log = deriveCombatLog(events, 1);
    expect(log.map((c) => c.sector)).toEqual(['North']);
  });
});

describe('deriveOrdersQueue — pending orders by ticks_remaining', () => {
  const orders = [
    { order_id: 1, unit_id: 'u1', action_type: 'move', ticks_remaining: 3, status: 'pending' },
    { order_id: 2, unit_id: 'u2', action_type: 'attack', ticks_remaining: 1, status: 'pending' },
    { order_id: 3, unit_id: 'u3', action_type: 'defend', ticks_remaining: 2, status: 'resolved' },
  ];

  it('shows only pending orders, soonest to resolve first, keeping ticks_remaining', () => {
    const queue = deriveOrdersQueue(orders);
    expect(queue.map((o) => o.order_id)).toEqual([2, 1]);
    expect(queue[0].ticks_remaining).toBe(1);
  });

  it('handles missing/empty input', () => {
    expect(deriveOrdersQueue()).toEqual([]);
  });
});

describe('deriveIntelReports — newest first', () => {
  const reports = [
    { report_id: 1, tick_published: 1, classification_level: 1, content: 'a' },
    { report_id: 2, tick_published: 3, classification_level: 4, content: 'b' },
    { report_id: 3, tick_published: 3, classification_level: 2, content: 'c' },
  ];

  it('orders by tick_published desc then report_id desc', () => {
    const out = deriveIntelReports(reports);
    expect(out.map((r) => r.report_id)).toEqual([3, 2, 1]);
  });

  it('handles empty input', () => {
    expect(deriveIntelReports()).toEqual([]);
  });
});

describe('deriveRawTable — columns + rows for the explorer', () => {
  it('derives the union of column names across rows, first-seen order', () => {
    const rows = [
      { unit_id: 'u1', status: 'idle' },
      { unit_id: 'u2', status: 'moving', sector: 'North' },
    ];
    const { columns, rows: out } = deriveRawTable(rows);
    expect(columns).toEqual(['unit_id', 'status', 'sector']);
    expect(out).toBe(rows);
  });

  it('handles empty input', () => {
    expect(deriveRawTable()).toEqual({ columns: [], rows: [] });
  });
});

describe('deriveDiplomacyTranscripts — newest first', () => {
  it('orders by tick desc then session_id desc', () => {
    const rows = [
      { session_id: 1, tick: 4, outcome: 'agreement' },
      { session_id: 3, tick: 5, outcome: 'end_talks' },
      { session_id: 2, tick: 5, outcome: 'max_exchanges' },
    ];
    expect(deriveDiplomacyTranscripts(rows).map((r) => r.session_id)).toEqual([3, 2, 1]);
  });

  it('handles empty input', () => {
    expect(deriveDiplomacyTranscripts()).toEqual([]);
  });
});
