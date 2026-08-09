/**
 * godModeStore — pure derivations for the god-mode transparency panels (#7):
 * the combat log, orders queue, intel reports, diplomacy transcripts and raw
 * DB explorer. Every panel is a thin reader of these functions, matching the
 * time-travel design where panels never own state (ADR 0001).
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
 * Pure intel reports (excludes press, inbox, and public mood). Newest first.
 * Rows arrive already tick-scoped.
 */
export function deriveIntelReports(reports = []) {
  return [...reports]
    .filter((r) => r.topic !== 'press_message' && r.topic !== 'public_mood')
    .sort((a, b) => b.tick_published - a.tick_published || b.report_id - a.report_id);
}

/**
 * Press messages from intelligence_reports (topic='press_message'), newest first.
 * Includes sender faction colouring hint via sender_agent_id prefix.
 */
export function derivePressFeed(reports = []) {
  return [...reports]
    .filter((r) => r.topic === 'press_message')
    .sort((a, b) => b.tick_published - a.tick_published || b.report_id - a.report_id);
}

/**
 * A2A inbox messages: all rows that have a target_agent_id set (directed),
 * sorted by priority first then newest.
 */
export function deriveInboxMessages(reports = []) {
  return [...reports]
    .filter((r) => r.target_agent_id != null)
    .sort((a, b) => {
      if (b.is_priority !== a.is_priority) return b.is_priority ? 1 : -1;
      return b.tick_published - a.tick_published || b.report_id - a.report_id;
    });
}

/**
 * Diplomacy events from the unified event stream at or before scrubTick.
 * Includes all diplomacy_* event types, in chronological order.
 */
export function deriveDiplomacyLog(events = [], scrubTick = Infinity) {
  return events
    .filter((e) => e.phase === 'diplomacy' && e.tick <= scrubTick)
    .map((e) => ({ log_id: e.log_id, tick: e.tick, event_type: e.event_type, agent_id: e.agent_id, ...e.detail }))
    .reverse();
}

/**
 * Public mood publications (topic='public_mood'), newest first.
 */
export function derivePublicMood(reports = []) {
  return [...reports]
    .filter((r) => r.topic === 'public_mood')
    .sort((a, b) => b.tick_published - a.tick_published || b.report_id - a.report_id);
}

/**
 * Diplomacy transcripts: full untruncated negotiation sessions, newest first.
 * Sorted by tick descending, then session_id descending so the newest session
 * in a tick appears first in the inspector.
 */
export function deriveDiplomacyTranscripts(rows = []) {
  return [...rows].sort(
    (a, b) => ((b.tick ?? 0) - (a.tick ?? 0)) || ((b.session_id ?? 0) - (a.session_id ?? 0))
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
