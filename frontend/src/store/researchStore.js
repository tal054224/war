/**
 * researchStore — pure derivations for the Research panel's two Smallville-style
 * evaluation tools: the information-diffusion tracer and the controlled-interview
 * probe. Like the other stores, these are pure shapers of already-fetched
 * backend payloads; the components are thin readers (ADR 0001 panel pattern).
 */

/**
 * Shape a diffusion payload into an SVG-ready series of awareness fractions per
 * tick: overall + per-faction (blue/red), each in [0, 1]. Returns `hasData`
 * false for empty/missing payloads so the chart can render an empty state.
 */
export function deriveDiffusionSeries(payload) {
  const timeline = payload?.timeline ?? [];
  if (!timeline.length) {
    return { points: [], maxTick: 0, hasData: false };
  }
  const points = timeline.map((t) => ({
    tick: t.tick,
    overall: t.aware_fraction ?? 0,
    blue: t.by_faction_fraction?.blue ?? 0,
    red: t.by_faction_fraction?.red ?? 0,
  }));
  const maxTick = points[points.length - 1].tick;
  return { points, maxTick, hasData: true };
}

/**
 * Split a diffusion payload into the aware table (sorted by first exposure) and
 * the unaware list, preserving evidence fields (source/similarity/matched_term).
 */
export function deriveDiffusionTable(payload) {
  const aware = [...(payload?.first_exposure ?? [])].sort(
    (a, b) => (a.first_tick - b.first_tick) || a.agent_id.localeCompare(b.agent_id)
  );
  const unaware = payload?.unaware ?? [];
  return { aware, unaware };
}

/**
 * Pivot an interview batch into a question×agent matrix. Agents become columns;
 * each question becomes a row whose `cells` map agent_id -> answer (missing
 * answers render as ''). Rows preserve the order questions first appear.
 */
export function deriveInterviewMatrix(batch) {
  const results = batch?.results ?? [];
  const agents = results.map((r) => ({
    agent_id: r.agent_id,
    role: r.role,
    faction_id: r.faction_id,
  }));

  const rowOrder = [];
  const rowById = new Map();
  for (const r of results) {
    for (const a of r.answers ?? []) {
      if (!rowById.has(a.question_id)) {
        const row = {
          question_id: a.question_id,
          category: a.category,
          question: a.question,
          cells: {},
        };
        rowById.set(a.question_id, row);
        rowOrder.push(row);
      }
      rowById.get(a.question_id).cells[r.agent_id] = a.answer ?? '';
    }
  }

  // Ensure every cell exists (missing answer -> '').
  for (const row of rowOrder) {
    for (const a of agents) {
      if (!(a.agent_id in row.cells)) row.cells[a.agent_id] = '';
    }
  }

  return { agents, rows: rowOrder };
}

/**
 * How many LLM calls a batch would cost: one per (question, agent) pair.
 */
export function interviewCallCount(questions = [], agentIds = []) {
  return (questions?.length ?? 0) * (agentIds?.length ?? 0);
}

/**
 * Normalize an interview question list so the UI can safely edit and submit it.
 * Missing ids become stable generated ids, categories default to "custom", and
 * text is trimmed.
 */
export function normalizeInterviewQuestions(questions = []) {
  return (questions ?? []).map((q, index) => ({
    id: q?.id?.trim() || `custom_${index + 1}`,
    category: q?.category?.trim() || 'custom',
    text: q?.text?.trim() || '',
  }));
}
