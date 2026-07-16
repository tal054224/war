/**
 * godModeStore — pure derivations for the god-mode transparency panels (#7):
 * the combat log, orders queue, intel reports and raw DB explorer. Every panel
 * is a thin reader of these functions, matching the time-travel design where
 * panels never own state (ADR 0001).
 *
 * The combat log is derived from the *same* unified event stream the timeline
 * replays (per the PRD: live and replay are driven by one stream), so it can
 * never disagree with the map. Orders, intel and raw rows are fetched from the
 * backend already scoped to the scrub tick; these functions just shape them.
 */

/**
 * Every combat result at or before `scrubTick`, newest first. Reads the
 * `combat_result` events out of the unified event stream so the combat log
 * lines up exactly with the map at the scrubbed moment.
 */
export function deriveCombatLog(events = [], scrubTick = Infinity) {
  return events
    .filter((e) => e.event_type === 'combat_result' && e.tick <= scrubTick)
    .map((e) => ({ log_id: e.log_id, tick: e.tick, ...e.detail }))
    .reverse();
}

/**
 * The active orders queue: pending orders only (resolved/cancelled ones have
 * already happened), soonest to resolve first, preserving `ticks_remaining` so
 * god-mode can see what is about to happen. Rows come from the per-tick world
 * snapshot, so `ticks_remaining` is the value it had *as of* that tick.
 */
export function deriveOrdersQueue(orders = []) {
  return [...orders]
    .filter((o) => o.status === 'pending')
    .sort((a, b) => a.ticks_remaining - b.ticks_remaining);
}

/**
 * Intel reports, newest first (tick_published desc, then report_id desc). Rows
 * arrive already tick-scoped; god-mode shows them ungated (clearance gating is
 * the spectator Agent Inspector's job).
 */
export function deriveIntelReports(reports = []) {
  return [...reports].sort(
    (a, b) => b.tick_published - a.tick_published || b.report_id - a.report_id
  );
}

/**
 * Shape raw explorer rows into { columns, rows }. Columns are the union of keys
 * across the rows in first-seen order, so the explorer can render any table
 * without knowing its schema in advance. Rows pass through unchanged (read-only).
 */
export function deriveRawTable(rows = []) {
  const columns = [];
  const seen = new Set();
  for (const row of rows) {
    for (const key of Object.keys(row)) {
      if (!seen.has(key)) {
        seen.add(key);
        columns.push(key);
      }
    }
  }
  return { columns, rows };
}
