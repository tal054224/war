import { memo, useState, useEffect, useMemo, useCallback } from 'react';
import {
  deriveCombatLog,
  deriveOrdersQueue,
  deriveIntelReports,
  derivePressFeed,
  deriveInboxMessages,
  deriveDiplomacyLog,
  derivePublicMood,
  deriveDiplomacyTranscripts,
  deriveRawTable,
} from '../store/godModeStore';

const STORAGE_KEY = 'war.godmode.panel-visibility.v1';

const PANEL_DEFS = [
  { key: 'orders', label: 'Orders', title: 'Pending orders queue' },
  { key: 'intel', label: 'Intel', title: 'Pure intelligence reports' },
  { key: 'press', label: 'Press', title: 'Press feed from intelligence reports' },
  { key: 'inbox', label: 'Inbox', title: 'A2A inbox messages' },
  { key: 'diplomacy', label: 'Diplomacy', title: 'Diplomacy event log' },
  { key: 'transcripts', label: 'Transcripts', title: 'Full diplomacy transcripts' },
  { key: 'mood', label: 'Mood', title: 'Public mood publications' },
  { key: 'combat', label: 'Combat', title: 'Combat log from the unified event stream' },
  { key: 'raw', label: 'Raw DB', title: 'Raw table explorer' },
];

const DEFAULT_VISIBILITY = Object.fromEntries(PANEL_DEFS.map(({ key }) => [key, true]));

function loadVisibility() {
  if (typeof window === 'undefined') return DEFAULT_VISIBILITY;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_VISIBILITY;
    return { ...DEFAULT_VISIBILITY, ...JSON.parse(raw) };
  } catch {
    return DEFAULT_VISIBILITY;
  }
}

/**
 * GodModePanels — the god-mode DB transparency layer (#7). Each section can
 * now be turned on/off independently so the operator can inspect only the
 * views they care about.
 */
function GodModePanels({
  events = [],
  scrubTick,
  collapsed = false,
  onToggleCollapse,
  onFetchTable,
  onFetchTables,
  onFetchSnapshot,
}) {
  const [visiblePanels, setVisiblePanels] = useState(loadVisibility);
  const [orders, setOrders] = useState([]);
  const [intel, setIntel] = useState([]);
  const [transcripts, setTranscripts] = useState([]);
  const [tables, setTables] = useState([]);
  const [rawTable, setRawTable] = useState('active_orders');
  const [rawRows, setRawRows] = useState([]);

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(visiblePanels));
    } catch {
      // Ignore storage failures; the toggles still work for this session.
    }
  }, [visiblePanels]);

  const togglePanel = useCallback((key) => {
    setVisiblePanels((prev) => ({ ...prev, [key]: !prev[key] }));
  }, []);

  const fetchIntelLike = visiblePanels.intel || visiblePanels.press || visiblePanels.inbox || visiblePanels.mood;

  // Combat log is derived purely from the event stream at the scrub tick.
  const combatLog = useMemo(
    () => (visiblePanels.combat ? deriveCombatLog(events, scrubTick) : []),
    [events, scrubTick, visiblePanels.combat]
  );

  // Diplomacy log derived from the event stream.
  const diplomacyLog = useMemo(
    () => (visiblePanels.diplomacy ? deriveDiplomacyLog(events, scrubTick) : []),
    [events, scrubTick, visiblePanels.diplomacy]
  );

  // Load the browsable table list only when the raw explorer is visible.
  useEffect(() => {
    if (!onFetchTables || !visiblePanels.raw) return undefined;
    let cancelled = false;
    onFetchTables().then((data) => {
      if (!cancelled) setTables(data?.tables || []);
    });
    return () => {
      cancelled = true;
    };
  }, [onFetchTables, visiblePanels.raw]);

  // Orders come from the per-tick world snapshot (ADR 0001 / #4).
  useEffect(() => {
    if (!onFetchSnapshot || !visiblePanels.orders) return undefined;
    let cancelled = false;
    onFetchSnapshot(scrubTick).then((snap) => {
      if (!cancelled) setOrders(snap?.world?.orders || []);
    });
    return () => {
      cancelled = true;
    };
  }, [onFetchSnapshot, scrubTick, visiblePanels.orders]);

  // intelligence_reports is append-only — tick-scoped read gives the full
  // inbox/press/mood/intel picture up to this moment.
  useEffect(() => {
    if (!onFetchTable || !fetchIntelLike) return undefined;
    let cancelled = false;
    onFetchTable('intelligence_reports', scrubTick).then((i) => {
      if (!cancelled) setIntel(i?.rows || []);
    });
    return () => {
      cancelled = true;
    };
  }, [onFetchTable, scrubTick, fetchIntelLike]);

  useEffect(() => {
    if (!onFetchTable || !visiblePanels.transcripts) return undefined;
    let cancelled = false;
    onFetchTable('diplomacy_transcripts', scrubTick).then((data) => {
      if (!cancelled) setTranscripts(data?.rows || []);
    });
    return () => {
      cancelled = true;
    };
  }, [onFetchTable, scrubTick, visiblePanels.transcripts]);

  // Raw explorer rows for the selected table, scoped to the scrub tick.
  const loadRaw = useCallback(() => {
    if (!onFetchTable || !visiblePanels.raw) return;
    onFetchTable(rawTable, scrubTick).then((data) => setRawRows(data?.rows || []));
  }, [onFetchTable, rawTable, scrubTick, visiblePanels.raw]);

  useEffect(() => {
    loadRaw();
  }, [loadRaw]);

  const ordersQueue = useMemo(() => deriveOrdersQueue(orders), [orders]);
  const intelReports = useMemo(() => deriveIntelReports(intel), [intel]);
  const pressFeed = useMemo(() => derivePressFeed(intel), [intel]);
  const inboxMessages = useMemo(() => deriveInboxMessages(intel), [intel]);
  const publicMood = useMemo(() => derivePublicMood(intel), [intel]);
  const diplomacyTranscripts = useMemo(
    () => deriveDiplomacyTranscripts(transcripts),
    [transcripts]
  );
  const raw = useMemo(() => deriveRawTable(rawRows), [rawRows]);

  const panelCount = PANEL_DEFS.filter(({ key }) => visiblePanels[key]).length;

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
        <>
          <div className="god-panels-controls">
            <span className="feature-toggles-label">Views:</span>
            <button
              type="button"
              className="god-panels-mini-btn"
              onClick={() => setVisiblePanels({ ...DEFAULT_VISIBILITY })}
              title="Turn all views on"
            >
              All
            </button>
            <button
              type="button"
              className="god-panels-mini-btn"
              onClick={() => setVisiblePanels(Object.fromEntries(PANEL_DEFS.map(({ key }) => [key, false])))}
              title="Turn all views off"
            >
              None
            </button>
            {PANEL_DEFS.map(({ key, label, title }) => (
              <label
                key={key}
                className={`feature-toggle ${visiblePanels[key] ? 'on' : 'off'}`}
                title={title}
              >
                <input
                  type="checkbox"
                  checked={visiblePanels[key]}
                  onChange={() => togglePanel(key)}
                />
                {label}
              </label>
            ))}
            <span className="god-panels-count">{panelCount}/{PANEL_DEFS.length}</span>
          </div>

          {panelCount === 0 ? (
            <div className="god-panels-empty">
              No views selected. Turn one back on to inspect it.
            </div>
          ) : (
            <div className="god-panels-grid">
              {visiblePanels.orders && (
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
              )}

              {visiblePanels.intel && (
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
              )}

              {visiblePanels.press && (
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
              )}

              {visiblePanels.inbox && (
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
              )}

              {visiblePanels.diplomacy && (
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
              )}

              {visiblePanels.transcripts && (
                <section className="god-panel god-panel-transcripts">
                  <h4>📝 Diplomacy Transcripts</h4>
                  {diplomacyTranscripts.length === 0 ? (
                    <div className="god-empty">No diplomacy transcripts yet.</div>
                  ) : (
                    diplomacyTranscripts.map((row) => (
                      <div key={row.session_id} className={`god-transcript god-transcript-${row.outcome}`}>
                        <div className="god-transcript-meta">
                          <span>D{row.tick}</span>
                          <span>{row.requester_id} ↔ {row.acceptor_id}</span>
                          <span>{row.exchanges} exchange{row.exchanges === 1 ? '' : 's'}</span>
                          <span className={`god-transcript-outcome outcome-${row.outcome}`}>
                            {row.outcome}
                          </span>
                        </div>
                        {row.agreement_text && (
                          <div className="god-transcript-agreement">✅ {row.agreement_text}</div>
                        )}
                        <pre className="god-transcript-text">{row.transcript}</pre>
                      </div>
                    ))
                  )}
                </section>
              )}

              {visiblePanels.mood && (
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
              )}

              {visiblePanels.combat && (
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
              )}

              {visiblePanels.raw && (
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
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}

export default memo(GodModePanels);
