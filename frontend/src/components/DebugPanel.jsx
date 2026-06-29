import { memo, useState, useCallback, useEffect } from 'react';

const MEMORY_TYPE_ICONS = {
  observation: '👁️',
  reflection: '💭',
  directive: '📋',
  plan: '📐',
};

const MEMORY_TYPE_COLORS = {
  observation: 'var(--text-secondary)',
  reflection: 'var(--accent-gold)',
  directive: 'var(--blue-team)',
  plan: 'var(--accent-green)',
};

function DebugPanel({ gameState, onFetchMemories, onFetchTickLog }) {
  const [isOpen, setIsOpen] = useState(false);
  const [activeTab, setActiveTab] = useState('memories'); // 'memories' | 'ticklog'
  const [selectedAgent, setSelectedAgent] = useState(null);
  const [memories, setMemories] = useState([]);
  const [tickLog, setTickLog] = useState([]);
  const [selectedTick, setSelectedTick] = useState(null);
  const [loadingMemories, setLoadingMemories] = useState(false);
  const [loadingLog, setLoadingLog] = useState(false);

  const agents = gameState?.agents || [];
  const currentTick = gameState?.tick || 0;

  // Load memories when agent changes
  const loadMemories = useCallback(async (agentId) => {
    if (!agentId || !onFetchMemories) return;
    setLoadingMemories(true);
    const data = await onFetchMemories(agentId);
    setMemories(data?.memories || []);
    setLoadingMemories(false);
  }, [onFetchMemories]);

  // Load tick log when tick changes
  const loadTickLog = useCallback(async (tick) => {
    if (tick == null || !onFetchTickLog) return;
    setLoadingLog(true);
    const data = await onFetchTickLog(tick);
    setTickLog(data?.events || []);
    setLoadingLog(false);
  }, [onFetchTickLog]);

  useEffect(() => {
    if (selectedAgent && activeTab === 'memories') {
      loadMemories(selectedAgent);
    }
  }, [selectedAgent, activeTab, loadMemories]);

  useEffect(() => {
    if (selectedTick != null && activeTab === 'ticklog') {
      loadTickLog(selectedTick);
    }
  }, [selectedTick, activeTab, loadTickLog]);

  // Auto-select first agent and current tick
  useEffect(() => {
    if (agents.length > 0 && !selectedAgent) {
      setSelectedAgent(agents[0].agent_id);
    }
  }, [agents, selectedAgent]);

  useEffect(() => {
    if (currentTick > 0 && selectedTick === null) {
      setSelectedTick(currentTick);
    }
  }, [currentTick, selectedTick]);

  if (!isOpen) {
    return (
      <button
        className="debug-toggle-btn"
        onClick={() => setIsOpen(true)}
        title="Open Debug Panel"
      >
        🔍 Debug
      </button>
    );
  }

  return (
    <div className="debug-panel">
      <div className="debug-panel-header">
        <div className="debug-panel-tabs">
          <button
            className={`debug-tab ${activeTab === 'memories' ? 'active' : ''}`}
            onClick={() => setActiveTab('memories')}
          >
            🧠 Memories
          </button>
          <button
            className={`debug-tab ${activeTab === 'ticklog' ? 'active' : ''}`}
            onClick={() => setActiveTab('ticklog')}
          >
            📜 Tick Log
          </button>
        </div>
        <button
          className="debug-close-btn"
          onClick={() => setIsOpen(false)}
        >
          ✕
        </button>
      </div>

      {activeTab === 'memories' && (
        <div className="debug-content">
          {/* Agent selector */}
          <div className="debug-selector">
            <label className="debug-selector-label">Agent</label>
            <select
              className="debug-select"
              value={selectedAgent || ''}
              onChange={(e) => setSelectedAgent(e.target.value)}
            >
              {agents.map((a) => (
                <option key={a.agent_id} value={a.agent_id}>
                  {a.name} ({a.role})
                </option>
              ))}
            </select>
            <button
              className="debug-refresh-btn"
              onClick={() => loadMemories(selectedAgent)}
              disabled={loadingMemories}
              title="Refresh memories"
            >
              {loadingMemories ? '⏳' : '🔄'}
            </button>
          </div>

          {/* Memory list */}
          <div className="debug-memory-list">
            {loadingMemories ? (
              <div className="debug-empty">Loading memories...</div>
            ) : memories.length === 0 ? (
              <div className="debug-empty">No memories recorded yet.</div>
            ) : (
              memories.map((m) => (
                <div key={m.memory_id} className={`debug-memory-card memory-type-${m.type}`}>
                  <div className="debug-memory-header">
                    <span className="debug-memory-type-icon">
                      {MEMORY_TYPE_ICONS[m.type] || '📄'}
                    </span>
                    <span
                      className="debug-memory-type"
                      style={{ color: MEMORY_TYPE_COLORS[m.type] }}
                    >
                      {m.type}
                    </span>
                    <span className="debug-memory-tick">Tick {m.tick_created}</span>
                    <span className="debug-memory-importance">
                      {'★'.repeat(Math.min(m.importance_score || 0, 10))}
                      {'☆'.repeat(Math.max(10 - (m.importance_score || 0), 0))}
                    </span>
                  </div>
                  <p className="debug-memory-text">{m.description}</p>
                  {m.last_accessed_tick && (
                    <span className="debug-memory-accessed">
                      Last accessed: Tick {m.last_accessed_tick}
                    </span>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {activeTab === 'ticklog' && (
        <div className="debug-content">
          {/* Tick selector */}
          <div className="debug-selector">
            <label className="debug-selector-label">Tick</label>
            <div className="debug-tick-nav">
              <button
                className="debug-tick-btn"
                onClick={() => setSelectedTick((t) => Math.max(1, (t || 1) - 1))}
                disabled={!selectedTick || selectedTick <= 1}
              >
                ◀
              </button>
              <span className="debug-tick-current">{selectedTick || 0}</span>
              <button
                className="debug-tick-btn"
                onClick={() => setSelectedTick((t) => Math.min(currentTick, (t || 0) + 1))}
                disabled={selectedTick >= currentTick}
              >
                ▶
              </button>
            </div>
            <button
              className="debug-refresh-btn"
              onClick={() => loadTickLog(selectedTick)}
              disabled={loadingLog}
              title="Refresh log"
            >
              {loadingLog ? '⏳' : '🔄'}
            </button>
          </div>

          {/* Event list */}
          <div className="debug-event-list">
            {loadingLog ? (
              <div className="debug-empty">Loading tick log...</div>
            ) : tickLog.length === 0 ? (
              <div className="debug-empty">No events for this tick.</div>
            ) : (
              tickLog.map((evt) => (
                <div key={evt.log_id} className={`debug-event-card phase-${evt.phase}`}>
                  <div className="debug-event-header">
                    <span className={`debug-event-phase phase-${evt.phase}`}>
                      {evt.phase}
                    </span>
                    <span className="debug-event-type">{evt.event_type}</span>
                    {evt.agent_id && (
                      <span className="debug-event-agent">{evt.agent_id}</span>
                    )}
                  </div>
                  <div className="debug-event-detail">
                    {typeof evt.detail === 'object'
                      ? Object.entries(evt.detail).map(([k, v]) => (
                          <div key={k} className="debug-event-field">
                            <span className="debug-event-key">{k}:</span>
                            <span className="debug-event-value">
                              {typeof v === 'string' ? v : JSON.stringify(v)}
                            </span>
                          </div>
                        ))
                      : <span>{String(evt.detail)}</span>
                    }
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export default memo(DebugPanel);
