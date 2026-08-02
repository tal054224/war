import { memo, useState, useEffect, useMemo, useCallback } from 'react';
import {
  deriveCombatLog,
  deriveOrdersQueue,
  deriveIntelReports,
  derivePressFeed,
  deriveInboxMessages,
  deriveDiplomacyLog,
  derivePublicMood,
  deriveRawTable,
} from '../store/godModeStore';

/**
 * GodModePanels — the god-mode DB transparency layer (#7): orders queue, intel
 * reports, combat log, raw DB explorer, plus panels for the PRD-15 features:
 * press feed, A2A inbox, diplomacy log, and public mood.
 * Every panel is a thin reader of the pure godModeStore. Strictly read-only.
 */
function GodModePanels({ events = [], scrubTick, collapsed = false, onToggleCollapse, onFetchTable, onFetchTables, onFetchSnapshot }) {
  const [orders, setOrders] = useState([]);
  const [intel, setIntel] = useState([]);
  const [tables, setTables] = useState([]);
  const [rawTable, setRawTable] = useState('active_orders');
  const [rawRows, setRawRows] = useState([]);

  // Combat log is derived purely from the event stream at the scrub tick.
  const combatLog = useMemo(
    () => deriveCombatLog(events, scrubTick),
    [events, scrubTick]
  );

  // Diplomacy log derived from the event stream.
  const diplomacyLog = useMemo(
    () => deriveDiplomacyLog(events, scrubTick),
    [events, scrubTick]
  );

  // Load the browsable table list once.
  useEffect(() => {
    if (!onFetchTables) return;
    onFetchTables().then((data) => setTables(data?.tables || []));
  }, [onFetchTables]);

  // Orders come from the per-tick world snapshot (ADR 0001 / #4).
  useEffect(() => {
    if (!onFetchSnapshot) return;
    let cancelled = false;
    onFetchSnapshot(scrubTick).then((snap) => {
      if (!cancelled) setOrders(snap?.world?.orders || []);
    });
    return () => { cancelled = true; };
  }, [onFetchSnapshot, scrubTick]);

  // intelligence_reports is append-only — tick-scoped read gives the full
  // inbox/press/mood/intel picture up to this moment.
  useEffect(() => {
    if (!onFetchTable) return;
    let cancelled = false;
    onFetchTable('intelligence_reports', scrubTick).then((i) => {
      if (!cancelled) setIntel(i?.rows || []);
    });
    return () => { cancelled = true; };
  }, [onFetchTable, scrubTick]);

  // Raw explorer rows for the selected table, scoped to the scrub tick.
  const loadRaw = useCallback(() => {
    if (!onFetchTable) return;
    onFetchTable(rawTable, scrubTick).then((data) => setRawRows(data?.rows || []));
  }, [onFetchTable, rawTable, scrubTick]);

  useEffect(() => {
    loadRaw();
  }, [loadRaw]);

  const ordersQueue = useMemo(() => deriveOrdersQueue(orders), [orders]);
  const intelReports = useMemo(() => deriveIntelReports(intel), [intel]);
  const pressFeed = useMemo(() => derivePressFeed(intel), [intel]);
  const inboxMessages = useMemo(() => deriveInboxMessages(intel), [intel]);
  const publicMood = useMemo(() => derivePublicMood(intel), [intel]);
  const raw = useMemo(() => deriveRawTable(rawRows), [rawRows]);

  return (
    <div className={`god-panels ${collapsed ? 'collapsed' : ''}`}>
      <div className="god-panels-header">
        🗄️ God-mode DB Transparency <span className="god-badge">as of Day {scrubTick}</span>
        <span className="god-panels-readonly">read-only</span>
        <button
          className="panel-collapse-btn"
          onClick={onToggleCollapse}
          title={collapsed ? 'Expand' : 'Collapse'}
          aria-expanded={!collapsed}
        >
          {collapsed ? '▸ Expand' : '▾ Collapse'}
        </button>
      </div>

      {!collapsed && (
      <div className="god-panels-grid">
        {/* Orders queue */}
        <section className="god-panel">
          <h4>📋 Orders Queue</h4>
          {ordersQueue.length === 0 ? (
            <div className="god-empty">No pending orders.</div>
          ) : (
            <table className="god-table">
              <thead>
                <tr><th>Unit</th><th>Action</th><th>Target</th><th>ETA</th></tr>
              </thead>
              <tbody>
                {ordersQueue.map((o) => (
                  <tr key={o.order_id}>
                    <td>{o.unit_id}</td>
                    <td>{o.action_type}</td>
                    <td>{o.target_sector_id || '—'}</td>
                    <td>{o.ticks_remaining} tick{o.ticks_remaining === 1 ? '' : 's'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>

        {/* Intel reports (pure intel — press and mood are in their own panels) */}
        <section className="god-panel">
          <h4>🛰️ Intel Reports</h4>
          {intelReports.length === 0 ? (
            <div className="god-empty">No intel reports.</div>
          ) : (
            intelReports.map((r) => (
              <div key={r.report_id} className="god-intel">
                <span className="god-intel-meta">
                  D{r.tick_published} · L{r.classification_level} · {r.topic || 'report'}
                  {r.is_priority && <span className="god-priority-badge">⚡ priority</span>}
                </span>
                <span className="god-intel-sender">{r.sender_agent_id || '—'} → {r.target_agent_id || 'broadcast'}</span>
                <span className="god-intel-content">{r.content}</span>
              </div>
            ))
          )}
        </section>

        {/* Press feed */}
        <section className="god-panel">
          <h4>🗞️ Press Feed</h4>
          {pressFeed.length === 0 ? (
            <div className="god-empty">No press messages yet.</div>
          ) : (
            pressFeed.map((r) => {
              const faction = r.sender_agent_id?.startsWith('blue') ? 'blue' : 'red';
              return (
                <div key={r.report_id} className={`god-press god-press-${faction}`}>
                  <span className="god-intel-meta">
                    D{r.tick_published} · {r.sender_agent_id || '—'}
                  </span>
                  <span className="god-intel-content">{r.content}</span>
                </div>
              );
            })
          )}
        </section>

        {/* A2A Inbox messages */}
        <section className="god-panel">
          <h4>📬 A2A Inbox</h4>
          {inboxMessages.length === 0 ? (
            <div className="god-empty">No inbox messages.</div>
          ) : (
            inboxMessages.map((r) => (
              <div key={r.report_id} className={`god-inbox ${r.is_priority ? 'god-inbox-priority' : ''}`}>
                <span className="god-intel-meta">
                  D{r.tick_published} · {r.topic || 'message'}
                  {r.is_priority && <span className="god-priority-badge">⚡</span>}
                </span>
                <span className="god-intel-sender">{r.sender_agent_id || '—'} → {r.target_agent_id}</span>
                <span className="god-intel-content">{r.content}</span>
              </div>
            ))
          )}
        </section>

        {/* Diplomacy log */}
        <section className="god-panel">
          <h4>🤝 Diplomacy Log</h4>
          {diplomacyLog.length === 0 ? (
            <div className="god-empty">No diplomacy events yet.</div>
          ) : (
            diplomacyLog.map((d, i) => {
              const icons = {
                diplomacy_session_started: '🤝',
                diplomacy_turn: '💬',
                diplomacy_agreement: '✅',
                diplomacy_session_complete: '🏁',
              };
              return (
                <div key={d.log_id ?? i} className="god-diplomacy">
                  <span className="god-intel-meta">
                    D{d.tick} · {icons[d.event_type] || '📌'} {d.event_type?.replace('diplomacy_', '')}
                  </span>
                  {d.agent_id && <span className="god-intel-sender">{d.agent_id}</span>}
                  {d.message && <span className="god-intel-content">{d.message}</span>}
                  {d.agreement && <span className="god-diplomacy-agreement">✅ {d.agreement}</span>}
                </div>
              );
            })
          )}
        </section>

        {/* Public mood */}
        <section className="god-panel">
          <h4>😤 Public Mood</h4>
          {publicMood.length === 0 ? (
            <div className="god-empty">No public mood data yet.</div>
          ) : (
            publicMood.map((r) => {
              let payload = {};
              try { payload = JSON.parse(r.content); } catch { payload = { summary: r.content }; }
              const faction = r.sender_agent_id?.startsWith('blue') ? 'blue' : 'red';
              const score = payload.mood_score ?? null;
              return (
                <div key={r.report_id} className={`god-mood god-mood-${faction}`}>
                  <span className="god-intel-meta">
                    D{r.tick_published} · {r.sender_agent_id || '—'}
                    {score !== null && (
                      <span className={`god-mood-score ${score >= 0 ? 'positive' : 'negative'}`}>
                        {score > 0 ? '+' : ''}{score}
                      </span>
                    )}
                  </span>
                  <span className="god-intel-content">{payload.summary || r.content}</span>
                </div>
              );
            })
          )}
        </section>

        {/* Combat log */}
        <section className="god-panel">
          <h4>⚔️ Combat Log</h4>
          {combatLog.length === 0 ? (
            <div className="god-empty">No combat yet.</div>
          ) : (
            combatLog.map((c) => (
              <div key={c.log_id} className="god-combat">
                <span className="god-combat-meta">D{c.tick} · {c.sector}</span>
                <span className="god-combat-summary">{c.summary}</span>
              </div>
            ))
          )}
        </section>

        {/* Raw DB explorer */}
        <section className="god-panel god-panel-raw">
          <h4>🗃️ Raw DB Explorer</h4>
          <div className="god-raw-controls">
            <select
              className="god-raw-select"
              value={rawTable}
              onChange={(e) => setRawTable(e.target.value)}
            >
              {tables.map((t) => (
                <option key={t.table} value={t.table}>
                  {t.table}{t.tick_column ? ' ⏱' : ''}
                </option>
              ))}
            </select>
            <span className="god-raw-count">{raw.rows.length} rows</span>
          </div>
          {raw.rows.length === 0 ? (
            <div className="god-empty">No rows.</div>
          ) : (
            <div className="god-raw-scroll">
              <table className="god-table">
                <thead>
                  <tr>{raw.columns.map((c) => <th key={c}>{c}</th>)}</tr>
                </thead>
                <tbody>
                  {raw.rows.map((row, i) => (
                    <tr key={i}>
                      {raw.columns.map((c) => (
                        <td key={c}>
                          {typeof row[c] === 'object' && row[c] !== null
                            ? JSON.stringify(row[c])
                            : String(row[c] ?? '')}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
      )}
    </div>
  );
}

export default memo(GodModePanels);
