import { memo, useState } from 'react';
import DiffusionChart from './DiffusionChart';
import { deriveDiffusionSeries, deriveDiffusionTable } from '../store/researchStore';

/**
 * DiffusionView — the "how did this information spread?" tool. Traces the
 * awareness of a signal across all agents over ticks with either a deterministic
 * keyword match (inbox + memory, no cost) or a semantic embedding match
 * (memory, one embedding call). Thin reader over researchStore derivations.
 */
function DiffusionView({ fetchDiffusion, currentTick }) {
  const [method, setMethod] = useState('keyword');
  const [query, setQuery] = useState('');
  const [threshold, setThreshold] = useState(0.6);
  const [loading, setLoading] = useState(false);
  const [payload, setPayload] = useState(null);

  const trace = async () => {
    if (!query.trim() || loading) return;
    setLoading(true);
    try {
      const result = await fetchDiffusion(query.trim(), {
        method,
        threshold,
        toTick: currentTick,
      });
      setPayload(result);
    } finally {
      setLoading(false);
    }
  };

  const series = deriveDiffusionSeries(payload);
  const { aware, unaware } = deriveDiffusionTable(payload);

  return (
    <div className="diffusion-view">
      <div className="diffusion-controls">
        <div className="diffusion-method-toggle">
          <button
            className={`event-filter-btn ${method === 'keyword' ? 'active' : ''}`}
            onClick={() => setMethod('keyword')}
          >
            Keyword
          </button>
          <button
            className={`event-filter-btn ${method === 'embedding' ? 'active' : ''}`}
            onClick={() => setMethod('embedding')}
          >
            Embedding
          </button>
        </div>
        <input
          className="diffusion-query-input"
          type="text"
          value={query}
          placeholder={
            method === 'keyword'
              ? 'term1, term2, …'
              : 'describe the information…'
          }
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && trace()}
        />
        {method === 'embedding' && (
          <label className="diffusion-threshold">
            similarity ≥ {threshold.toFixed(2)}
            <input
              type="range"
              min="0.3"
              max="0.9"
              step="0.05"
              value={threshold}
              onChange={(e) => setThreshold(Number(e.target.value))}
            />
          </label>
        )}
        <button className="diffusion-trace-btn" onClick={trace} disabled={loading || !query.trim()}>
          {loading ? 'Tracing…' : 'Trace'}
        </button>
      </div>
      <div className="diffusion-hint">
        {method === 'keyword'
          ? 'Deterministic: matches inbox + memory, no token cost.'
          : 'Semantic: uses 1 embedding call per trace (costs tokens).'}
      </div>

      {payload && (
        <>
          <DiffusionChart series={series} />
          <div className="diffusion-summary">
            {aware.length} / {payload.total_agents} agents aware · {unaware.length} unaware
          </div>
          <div className="diffusion-table-wrap">
            <table className="diffusion-table">
              <thead>
                <tr>
                  <th>Agent</th>
                  <th>Role</th>
                  <th>Faction</th>
                  <th>First</th>
                  <th>Source</th>
                  <th>Sim</th>
                  <th>Evidence</th>
                </tr>
              </thead>
              <tbody>
                {aware.map((r) => (
                  <tr key={r.agent_id} className={`faction-${r.faction_id}`}>
                    <td>{r.agent_id.replace(/_/g, ' ')}</td>
                    <td>{r.role}</td>
                    <td>{r.faction_id}</td>
                    <td>Day {r.first_tick}</td>
                    <td>
                      {r.source}
                      {r.matched_term ? ` · "${r.matched_term}"` : ''}
                    </td>
                    <td>{r.similarity != null ? r.similarity.toFixed(2) : '—'}</td>
                    <td className="diffusion-evidence">{r.evidence_text}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {unaware.length > 0 && (
            <details className="diffusion-unaware">
              <summary>Unaware ({unaware.length})</summary>
              <ul>
                {unaware.map((u) => (
                  <li key={u.agent_id}>
                    {u.agent_id.replace(/_/g, ' ')} — {u.role} ({u.faction_id})
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </div>
  );
}

export default memo(DiffusionView);
