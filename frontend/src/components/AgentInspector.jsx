import { memo, useState, useEffect, useCallback, useMemo } from 'react';
import { deriveAgentInspector } from '../store/agentInspectorStore';

const MEMORY_TYPE_ICONS = {
  observation: '👁️',
  reflection: '💭',
  directive: '📋',
  plan: '📐',
};

const ROLE_ICONS = {
  pm: '🏛️',
  general: '⭐',
  battalion_cmdr: '🪖',
  intel_officer: '🔭',
  press: '🗞️',
  common_people: '👥',
};

function roleIcon(role) {
  return ROLE_ICONS[role] ?? '🤖';
}

/**
 * AgentInspector — a thin reader of the pure agentInspectorStore (issue #6).
 * It fetches the selected agent's memories, intel and (god-mode) reasoning, then
 * lets deriveAgentInspector time-scope everything to the current scrub tick and
 * apply clearance gating. In spectator view it shows the clean layer; god-mode
 * layers the exact prompt + raw LLM response and ungates intel.
 */
function AgentInspector({
  agents = [],
  scrubTick,
  godMode,
  collapsed = false,
  onToggleCollapse,
  onFetchMemories,
  onFetchIntel,
  onFetchReasoning,
}) {
  const [selectedAgent, setSelectedAgent] = useState(null);
  const [memories, setMemories] = useState([]);
  const [intel, setIntel] = useState([]);
  const [clearance, setClearance] = useState(0);
  const [reasoning, setReasoning] = useState(null);
  const [loading, setLoading] = useState(false);

  // Auto-select the first agent.
  useEffect(() => {
    if (agents.length > 0 && !selectedAgent) {
      setSelectedAgent(agents[0].agent_id);
    }
  }, [agents, selectedAgent]);

  const selected = useMemo(
    () => agents.find((a) => a.agent_id === selectedAgent) || null,
    [agents, selectedAgent]
  );

  const load = useCallback(async () => {
    if (!selectedAgent) return;
    setLoading(true);
    const [mem, intelData, reasoningData] = await Promise.all([
      onFetchMemories ? onFetchMemories(selectedAgent, 500, scrubTick) : null,
      onFetchIntel ? onFetchIntel(selectedAgent, scrubTick) : null,
      godMode && onFetchReasoning ? onFetchReasoning(selectedAgent, scrubTick) : null,
    ]);
    setMemories(mem?.memories || []);
    setIntel(intelData?.reports || []);
    setClearance(
      intelData?.clearance_level ?? selected?.clearance_level ?? 0
    );
    setReasoning(reasoningData || null);
    setLoading(false);
  }, [selectedAgent, scrubTick, godMode, onFetchMemories, onFetchIntel, onFetchReasoning, selected]);

  useEffect(() => {
    if (!selectedAgent) return;
    load();
  }, [load, selectedAgent]);

  const view = useMemo(
    () =>
      deriveAgentInspector({
        scrubTick,
        agentClearance: clearance,
        memories,
        intel,
        reasoning,
        godMode,
      }),
    [scrubTick, clearance, memories, intel, reasoning, godMode]
  );

  return (
    <div className={`agent-inspector ${godMode ? 'god-mode' : ''} ${collapsed ? 'collapsed' : ''}`}>
      <div className="agent-inspector-header">
        <span className="agent-inspector-title">
          🕵️ Agent Inspector {godMode && <span className="god-badge">GOD-MODE</span>}
        </span>
        <span className="agent-inspector-tick">as of Day {scrubTick}</span>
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
      <div className="agent-inspector-selector">
        <select
          className="agent-inspector-select"
          value={selectedAgent || ''}
          onChange={(e) => setSelectedAgent(e.target.value)}
        >
          {agents.map((a) => (
            <option key={a.agent_id} value={a.agent_id}>
              {roleIcon(a.role)} {a.name} ({a.role})
            </option>
          ))}
        </select>
        {selected && (
          <span className="agent-inspector-clearance">
            {roleIcon(selected.role)} {selected.role} · Clearance {clearance}
          </span>
        )}
      </div>

      {loading ? (
        <div className="agent-inspector-empty">Loading agent…</div>
      ) : (
        <div className="agent-inspector-body">
          {/* Memory stream */}
          <section className="agent-inspector-section">
            <h4>🧠 Memory Stream</h4>
            {view.memoryStream.length === 0 ? (
              <div className="agent-inspector-empty">No memories yet.</div>
            ) : (
              view.memoryStream.map((m) => (
                <div key={m.memory_id} className={`ai-memory memory-type-${m.type}`}>
                  <span className="ai-memory-icon">{MEMORY_TYPE_ICONS[m.type] || '📄'}</span>
                  <span className="ai-memory-tick">D{m.tick_created}</span>
                  <span className="ai-memory-text">{m.description}</span>
                </div>
              ))
            )}
          </section>

          {/* Plan / reasoning */}
          <section className="agent-inspector-section">
            <h4>📐 Plan / Reasoning</h4>
            {view.plans.length === 0 ? (
              <div className="agent-inspector-empty">No plans recorded.</div>
            ) : (
              view.plans.map((m) => (
                <div key={m.memory_id} className="ai-plan">
                  <span className="ai-memory-tick">D{m.tick_created}</span> {m.description}
                </div>
              ))
            )}
          </section>

          {/* Reflections */}
          <section className="agent-inspector-section">
            <h4>💭 Reflections</h4>
            {view.reflections.length === 0 ? (
              <div className="agent-inspector-empty">No reflections yet.</div>
            ) : (
              view.reflections.map((m) => (
                <div key={m.memory_id} className="ai-reflection">
                  <span className="ai-memory-tick">D{m.tick_created}</span> {m.description}
                </div>
              ))
            )}
          </section>

          {/* Intel */}
          <section className="agent-inspector-section">
            <h4>
              🛰️ Intel {godMode ? '(ungated)' : `(clearance ≤ ${clearance})`}
            </h4>
            {view.intel.length === 0 ? (
              <div className="agent-inspector-empty">No intel available.</div>
            ) : (
              view.intel.map((r) => (
                <div key={r.report_id} className="ai-intel">
                  <span className="ai-intel-meta">
                    D{r.tick_published} · L{r.classification_level} · {r.topic || 'report'}
                  </span>
                  <span className="ai-intel-content">{r.content}</span>
                </div>
              ))
            )}
          </section>

          {/* God-mode: exact prompt + raw response */}
          {godMode && (
            <section className="agent-inspector-section ai-reasoning">
              <h4>🔬 Prompt &amp; Raw Response</h4>
              <div className="ai-reasoning-block">
                <div className="ai-reasoning-label">FUNCTIONS INVOKED</div>
                {view.toolCalls.length === 0 ? (
                  <div className="agent-inspector-empty">No functions invoked this day.</div>
                ) : (
                  <ol className="ai-tool-calls">
                    {view.toolCalls.map((c, i) => (
                      <li key={`${c.name}-${i}`} className="ai-tool-call">
                        <code className="ai-tool-call-name">{c.name}()</code>
                        {c.args && Object.keys(c.args).length > 0 && (
                          <span className="ai-tool-call-args">
                            {Object.entries(c.args)
                              .map(([k, v]) => `${k}: ${typeof v === 'string' ? v : JSON.stringify(v)}`)
                              .join(' · ')}
                          </span>
                        )}
                      </li>
                    ))}
                  </ol>
                )}
              </div>
              {view.reasoning ? (
                <>
                  <div className="ai-reasoning-block">
                    <div className="ai-reasoning-label">PROMPT</div>
                    <pre className="ai-reasoning-pre">{view.reasoning.prompt}</pre>
                  </div>
                  <div className="ai-reasoning-block">
                    <div className="ai-reasoning-label">RAW RESPONSE</div>
                    <pre className="ai-reasoning-pre">{view.reasoning.response}</pre>
                  </div>
                </>
              ) : (
                <div className="agent-inspector-empty">
                  No reasoning persisted for this agent at Day {scrubTick}.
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

export default memo(AgentInspector);
