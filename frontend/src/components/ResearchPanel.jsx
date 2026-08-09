import { memo, useState } from 'react';
import DiffusionView from './DiffusionView';
import InterviewView from './InterviewView';

/**
 * ResearchPanel — the always-available "Research" panel (Smallville-style
 * aggregate evaluation). Two tabs: the information-Diffusion tracer and the
 * controlled-Interview probe. A thin container that switches views and forwards
 * the research fetchers; the views own their own local state.
 */
function ResearchPanel({
  agents,
  currentTick,
  collapsed = false,
  onToggleCollapse,
  fetchDiffusion,
  fetchInterviewQuestions,
  runInterview,
  fetchInterviewBatches,
  fetchInterviewBatch,
}) {
  const [tab, setTab] = useState('diffusion');

  return (
    <div className={`research-panel ${collapsed ? 'collapsed' : ''}`}>
      <div className="research-panel-header">
        <span className="research-panel-title">🔬 Research</span>
        <div className="research-tabs">
          <button
            className={`event-filter-btn ${tab === 'diffusion' ? 'active' : ''}`}
            onClick={() => setTab('diffusion')}
          >
            Diffusion
          </button>
          <button
            className={`event-filter-btn ${tab === 'interviews' ? 'active' : ''}`}
            onClick={() => setTab('interviews')}
          >
            Interviews
          </button>
        </div>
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
        <div className="research-panel-body">
          {tab === 'diffusion' ? (
            <DiffusionView fetchDiffusion={fetchDiffusion} currentTick={currentTick} />
          ) : (
            <InterviewView
              fetchInterviewQuestions={fetchInterviewQuestions}
              runInterview={runInterview}
              fetchInterviewBatches={fetchInterviewBatches}
              fetchInterviewBatch={fetchInterviewBatch}
              agents={agents}
            />
          )}
        </div>
      )}
    </div>
  );
}

export default memo(ResearchPanel);
