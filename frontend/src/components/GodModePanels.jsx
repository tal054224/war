import { memo, useState, useEffect, useMemo, useCallback } from 'react';
import {
  deriveCombatLog,
  deriveOrdersQueue,
  deriveIntelReports,
  deriveRawTable,
} from '../store/godModeStore';

/**
 * GodModePanels — the god-mode DB transparency layer (#7): orders queue, intel
 * reports, combat log and a raw DB explorer. Every panel is a thin reader of the
 * pure godModeStore. The combat log reads the unified event stream the timeline
 * already holds; orders/intel/raw rows are fetched from the backend scoped to the
 * current scrub tick. Everything here is strictly read-only.
 */
function GodModePanels({ events = [], scrubTick, onFetchTable, onFetchTables, onFetchSnapshot }) {
  const [orders, setOrders] = useState([]);
  const [intel, setIntel] = useState([]);
  const [tables, setTables] = useState([]);
  const [rawTable, setRawTable] = useState('active_orders');
  const [rawRows, setRawRows] = useState([]);
  const [collapsed, setCollapsed] = useState(false);

  // Combat log is derived purely from the event stream at the scrub tick.
  const combatLog = useMemo(
    () => deriveCombatLog(events, scrubTick),
    [events, scrubTick]
  );

  // Load the browsable table list once.
  useEffect(() => {
    if (!onFetchTables) return;
    onFetchTables().then((data) => setTables(data?.tables || []));
  }, [onFetchTables]);

  // Orders come from the per-tick world snapshot, NOT the live active_orders
  // table: active_orders is mutated in place (ticks_remaining decremented,
  // status flipped to resolved) as the game advances, so it cannot reconstruct
  // what was pending "as of" a past tick. The snapshot captured that tick's
  // pending queue with the ticks_remaining values it had then (ADR 0001 / #4).
  // Intel is append-only, so the tick-scoped table read is accurate.
  useEffect(() => {
    if (!onFetchSnapshot) return;
    let cancelled = false;
    onFetchSnapshot(scrubTick).then((snap) => {
      if (!cancelled) setOrders(snap?.world?.orders || []);
    });
    return () => {
      cancelled = true;
    };
  }, [onFetchSnapshot, scrubTick]);

  useEffect(() => {
    if (!onFetchTable) return;
    let cancelled = false;
    onFetchTable('intelligence_reports', scrubTick).then((i) => {
      if (!cancelled) setIntel(i?.rows || []);
    });
    return () => {
      cancelled = true;
    };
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
  const raw = useMemo(() => deriveRawTable(rawRows), [rawRows]);

  return (
    <div className={`god-panels ${collapsed ? 'collapsed' : ''}`}>
      <div className="god-panels-header">
        🗄️ God-mode DB Transparency <span className="god-badge">as of Day {scrubTick}</span>
        <span className="god-panels-readonly">read-only</span>
        <button
          className="panel-collapse-btn"
          onClick={() => setCollapsed((c) => !c)}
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

        {/* Intel reports */}
        <section className="god-panel">
          <h4>🛰️ Intel Reports</h4>
          {intelReports.length === 0 ? (
            <div className="god-empty">No intel reports.</div>
          ) : (
            intelReports.map((r) => (
              <div key={r.report_id} className="god-intel">
                <span className="god-intel-meta">
                  D{r.tick_published} · L{r.classification_level} · {r.topic || 'report'}
                </span>
                <span className="god-intel-content">{r.content}</span>
              </div>
            ))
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
