import { memo, useState, useMemo } from 'react';
import ResizablePanel from './ResizablePanel';

const EVENT_ICONS = {
  agent_response: { icon: '🤖', label: 'Agent acted', category: 'agents' },
  agent_error: { icon: '❌', label: 'Agent error', category: 'agents' },
  agent_reran: { icon: '🔄', label: 'Agent reran (interrupt)', category: 'agents' },
  reflection_generated: { icon: '💭', label: 'Reflection', category: 'agents' },
  observation_injected: { icon: '👁️', label: 'Observation injected', category: 'agents' },
  combat_result: { icon: '⚔️', label: 'Combat', category: 'combat' },
  sector_captured: { icon: '🚩', label: 'Sector captured', category: 'combat' },
  unit_moved: { icon: '🏃', label: 'Unit moved', category: 'combat' },
  orders_committed: { icon: '📋', label: 'Orders committed', category: 'orders' },
  diplomacy_session_started: { icon: '🤝', label: 'Diplomacy started', category: 'diplomacy' },
  diplomacy_turn: { icon: '💬', label: 'Diplomacy turn', category: 'diplomacy' },
  diplomacy_agreement: { icon: '✅', label: 'Agreement reached', category: 'diplomacy' },
  diplomacy_session_complete: { icon: '🤝', label: 'Session ended', category: 'diplomacy' },
  interrupt_triggered: { icon: '⚡', label: 'Interrupt triggered', category: 'agents' },
  public_mood_morale_applied: { icon: '😤', label: 'Mood → Morale', category: 'mood' },
  press_message_published: { icon: '🗞️', label: 'Press published', category: 'mood' },
  public_mood_published: { icon: '📊', label: 'Public mood published', category: 'mood' },
};

const FILTERS = [
  { key: 'all', label: 'All' },
  { key: 'combat', label: '⚔️ Combat' },
  { key: 'agents', label: '🤖 Agents' },
  { key: 'diplomacy', label: '🤝 Diplomacy' },
  { key: 'mood', label: '😤 Mood & Press' },
  { key: 'orders', label: '📋 Orders' },
];

function formatDetail(detail) {
  if (!detail) return '';
  try {
    return JSON.stringify(detail, null, 2);
  } catch {
    return String(detail);
  }
}

function EventRow({ event }) {
  const [expanded, setExpanded] = useState(false);
  const meta = EVENT_ICONS[event.event_type] || { icon: '📝', label: event.event_type, category: 'other' };
  const agentName = event.agent_id ? event.agent_id.replace(/_/g, ' ') : null;

  return (
    <div className={`event-row event-category-${meta.category}`}>
      <div
        className="event-row-summary"
        onClick={() => setExpanded((e) => !e)}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => e.key === 'Enter' && setExpanded((x) => !x)}
      >
        <span className="event-tick-badge">D{event.tick}</span>
        <span className="event-phase-tag">{event.phase}</span>
        <span className="event-icon">{meta.icon}</span>
        <span className="event-label">{meta.label}</span>
        {agentName && <span className="event-agent">{agentName}</span>}
        {event.detail && (
          <span className="event-expand-hint">{expanded ? '▴' : '▾'}</span>
        )}
      </div>
      {expanded && event.detail && (
        <pre className="event-detail">{formatDetail(event.detail)}</pre>
      )}
    </div>
  );
}

/**
 * EventLog — renders the unified tick_log event stream with icons, filters,
 * and expandable detail rows. Scoped to scrubTick; reads timeline.events directly.
 */
function EventLog({ events = [], scrubTick, collapsed = false, onToggleCollapse }) {
  const [filter, setFilter] = useState('all');

  const filteredEvents = useMemo(() => {
    const scoped = events.filter((e) => e.tick <= scrubTick);
    if (filter === 'all') return [...scoped].reverse();
    const meta = Object.fromEntries(
      Object.entries(EVENT_ICONS).map(([k, v]) => [k, v.category])
    );
    return scoped
      .filter((e) => (meta[e.event_type] ?? 'other') === filter)
      .reverse();
  }, [events, scrubTick, filter]);

  return (
    <div className={`event-log ${collapsed ? 'collapsed' : ''}`}>
      <div className="event-log-header">
        <span className="event-log-title">📜 Event Log</span>
        <span className="god-badge">as of Day {scrubTick}</span>
        <div className="event-log-filters">
          {FILTERS.map(({ key, label }) => (
            <button
              key={key}
              className={`event-filter-btn ${filter === key ? 'active' : ''}`}
              onClick={() => setFilter(key)}
            >
              {label}
            </button>
          ))}
        </div>
        <span className="event-log-count">{filteredEvents.length} events</span>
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
        <div className="event-log-body">
          {filteredEvents.length === 0 ? (
            <div className="god-empty">No events yet.</div>
          ) : (
            filteredEvents.map((e) => (
              <EventRow key={e.log_id ?? `${e.tick}-${e.event_type}-${e.agent_id}`} event={e} />
            ))
          )}
        </div>
      )}
    </div>
  );
}

export default memo(EventLog);
