import { memo, useState, useEffect, useCallback, useRef } from 'react';
import {
  deriveInterviewMatrix,
  interviewCallCount,
  normalizeInterviewQuestions,
} from '../store/researchStore';

const ROLE_ICONS = {
  pm: '🏛️',
  general: '⭐',
  battalion_cmdr: '🪖',
  intel_officer: '🔭',
  press: '🗞️',
  common_people: '👥',
};
const roleIcon = (role) => ROLE_ICONS[role] ?? '🤖';

function InterviewCell({ answer }) {
  const [expanded, setExpanded] = useState(false);
  if (!answer) return <td className="interview-cell interview-cell-empty">—</td>;
  const long = answer.length > 140;
  return (
    <td className="interview-cell" onClick={() => long && setExpanded((e) => !e)}>
      {long && !expanded ? `${answer.slice(0, 140)}…` : answer}
    </td>
  );
}

function makeQuestionId(counterRef) {
  const next = counterRef.current + 1;
  counterRef.current = next;
  return `custom_${Date.now()}_${next}`;
}

/**
 * InterviewView — the controlled-interview probe. Runs a fixed battery of
 * questions against a chosen agent set (one LLM call per question per agent),
 * and renders the answers as a side-by-side question×agent matrix. Past batches
 * can be reloaded from the dropdown. Thin reader over researchStore.
 */
function InterviewView({
  fetchInterviewQuestions,
  runInterview,
  fetchInterviewBatches,
  fetchInterviewBatch,
  agents,
}) {
  const [questions, setQuestions] = useState([]);
  const defaultQuestionsRef = useRef([]);
  const questionSeqRef = useRef(0);
  const [batches, setBatches] = useState([]);
  const [label, setLabel] = useState('');
  const [selectedAgents, setSelectedAgents] = useState([]);
  const [batch, setBatch] = useState(null);
  const [loading, setLoading] = useState(false);

  const allAgentIds = (agents ?? []).map((a) => a.agent_id);

  const refreshBatches = useCallback(async () => {
    const res = await fetchInterviewBatches();
    if (res?.batches) setBatches(res.batches);
  }, [fetchInterviewBatches]);

  useEffect(() => {
    (async () => {
      const q = await fetchInterviewQuestions();
      if (q?.questions) {
        const normalized = normalizeInterviewQuestions(q.questions);
        defaultQuestionsRef.current = normalized;
        setQuestions(normalized);
      }
      await refreshBatches();
    })();
  }, [fetchInterviewQuestions, refreshBatches]);

  const targetIds = selectedAgents.length ? selectedAgents : allAgentIds;
  const callCount = interviewCallCount(questions, targetIds);
  const hasBlankQuestions = questions.some((q) => !q.text.trim());

  const toggleAgent = (id) => {
    setSelectedAgents((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const addQuestion = () => {
    setQuestions((prev) => [
      ...prev,
      { id: makeQuestionId(questionSeqRef), category: 'custom', text: '' },
    ]);
  };

  const resetQuestions = () => {
    setQuestions(defaultQuestionsRef.current.map((q) => ({ ...q })));
  };

  const updateQuestion = (id, patch) => {
    setQuestions((prev) =>
      prev.map((q) => (q.id === id ? { ...q, ...patch } : q))
    );
  };

  const removeQuestion = (id) => {
    setQuestions((prev) => prev.filter((q) => q.id !== id));
  };

  const run = async () => {
    if (loading || !questions.length || hasBlankQuestions || !targetIds.length) return;
    setLoading(true);
    try {
      const runQuestions = normalizeInterviewQuestions(questions);
      const result = await runInterview({
        questions: runQuestions,
        agentIds: selectedAgents.length ? selectedAgents : undefined,
        label: label.trim() || undefined,
      });
      setBatch(result);
      await refreshBatches();
    } finally {
      setLoading(false);
    }
  };

  const loadBatch = async (batchId) => {
    if (!batchId) return;
    const result = await fetchInterviewBatch(batchId);
    setBatch(result);
  };

  const { agents: matrixAgents, rows } = deriveInterviewMatrix(batch);

  // Group rows by category for readable section headers.
  const grouped = [];
  let lastCat = null;
  for (const row of rows) {
    if (row.category !== lastCat) {
      grouped.push({ header: row.category });
      lastCat = row.category;
    }
    grouped.push({ row });
  }

  return (
    <div className="interview-view">
      <div className="interview-controls">
        <input
          className="interview-label-input"
          type="text"
          value={label}
          placeholder="batch label (optional)"
          onChange={(e) => setLabel(e.target.value)}
        />
        <button className="interview-mini-btn" onClick={addQuestion}>
          + Add question
        </button>
        <button className="interview-mini-btn" onClick={resetQuestions} disabled={!defaultQuestionsRef.current.length}>
          Reset defaults
        </button>
        <select
          className="interview-batch-select"
          onChange={(e) => loadBatch(e.target.value)}
          defaultValue=""
        >
          <option value="">— load past batch —</option>
          {batches.map((b) => (
            <option key={b.batch_id} value={b.batch_id}>
              {b.label ? `${b.label} · ` : ''}Day {b.tick} · {b.agent_count}a×{b.question_count}q
            </option>
          ))}
        </select>
        <button
          className="interview-run-btn"
          onClick={run}
          disabled={loading || !questions.length || hasBlankQuestions || !targetIds.length}
        >
          {loading ? 'Running…' : `Run interview (${callCount} calls)`}
        </button>
      </div>

      <div className="interview-question-list">
        {questions.map((question, index) => (
          <div key={question.id} className="interview-question-card">
            <div className="interview-question-card-head">
              <span className="interview-question-number">Q{index + 1}</span>
              <input
                className="interview-question-id"
                type="text"
                value={question.id}
                readOnly
                title="Question id"
              />
              <select
                className="interview-question-category"
                value={question.category}
                onChange={(e) => updateQuestion(question.id, { category: e.target.value })}
              >
                <option value="custom">custom</option>
                <option value="self_knowledge">self_knowledge</option>
                <option value="memory">memory</option>
                <option value="situational_awareness">situational_awareness</option>
                <option value="plans">plans</option>
                <option value="reflection">reflection</option>
                <option value="relationships">relationships</option>
              </select>
              <button className="interview-mini-btn" onClick={() => removeQuestion(question.id)}>
                Remove
              </button>
            </div>
            <textarea
              className="interview-question-text"
              value={question.text}
              placeholder="Type a custom interview question"
              onChange={(e) => updateQuestion(question.id, { text: e.target.value })}
              rows={2}
            />
          </div>
        ))}
      </div>

      <div className="interview-agent-picker">
        <span className="interview-picker-label">
          Agents ({targetIds.length}{selectedAgents.length ? '' : ' · all'}):
        </span>
        {(agents ?? []).map((a) => (
          <button
            key={a.agent_id}
            className={`interview-agent-chip ${selectedAgents.includes(a.agent_id) ? 'active' : ''}`}
            onClick={() => toggleAgent(a.agent_id)}
            title={a.agent_id}
          >
            {roleIcon(a.role)} {a.agent_id.replace(/_/g, ' ')}
          </button>
        ))}
      </div>
      <div className="interview-cost-warning">
        ⚠️ One LLM call per question per agent — {callCount} calls this run.
        {hasBlankQuestions ? ' Fill in every question before running.' : ''}
      </div>

      {batch && (
        <div className="interview-matrix-wrap">
          <table className="interview-matrix">
            <thead>
              <tr>
                <th className="interview-q-col">Question</th>
                {matrixAgents.map((a) => (
                  <th key={a.agent_id} className={`faction-${a.faction_id}`} title={a.agent_id}>
                    {roleIcon(a.role)} {a.agent_id.replace(/_/g, ' ')}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {grouped.map((item, i) =>
                item.header ? (
                  <tr key={`h-${i}`} className="interview-category-row">
                    <td colSpan={matrixAgents.length + 1}>{item.header}</td>
                  </tr>
                ) : (
                  <tr key={item.row.question_id}>
                    <td className="interview-q-col">{item.row.question}</td>
                    {matrixAgents.map((a) => (
                      <InterviewCell key={a.agent_id} answer={item.row.cells[a.agent_id]} />
                    ))}
                  </tr>
                )
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default memo(InterviewView);
