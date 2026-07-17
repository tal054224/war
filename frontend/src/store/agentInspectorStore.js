/**
 * agentInspectorStore — pure derivation for the god-mode Agent Inspector
 * (issue #6). Given an agent's fetched data and the current scrub position, it
 * derives what the inspector shows *as of* that tick. The Agent Inspector
 * component is a thin reader of this function, matching the time-travel design
 * where panels are pure readers (ADR 0001).
 *
 * All per-agent data (memories, intel, prompt/response) is fetched from the
 * backend; this module time-scopes it to the scrub tick and applies clearance
 * gating (spectator) vs. full transparency (god-mode).
 */

/**
 * @param {object} input
 * @param {number} input.scrubTick        the tick currently scrubbed to
 * @param {number} [input.agentClearance] the selected agent's clearance level
 * @param {Array}  [input.memories]       agent memory rows (tick_created, type, ...)
 * @param {Array}  [input.intel]          intel report rows (tick_published, classification_level, ...)
 * @param {object} [input.reasoning]      { prompt, response, tool_calls } for the scrub tick
 * @param {boolean} [input.godMode]       whether god-mode transparency is on
 */
export function deriveAgentInspector({
  scrubTick,
  agentClearance,
  memories = [],
  intel = [],
  reasoning = null,
  godMode = false,
} = {}) {
  const memoryStream = memories.filter((m) => m.tick_created <= scrubTick);
  const plans = memoryStream.filter((m) => m.type === 'plan');
  const reflections = memoryStream.filter((m) => m.type === 'reflection');

  const visibleIntel = intel
    .filter((r) => r.tick_published <= scrubTick)
    .filter((r) => godMode || r.classification_level <= (agentClearance ?? 0));

  return {
    memoryStream,
    plans,
    reflections,
    intel: visibleIntel,
    reasoning: godMode ? reasoning : null,
    toolCalls: godMode ? (reasoning?.tool_calls ?? []) : [],
  };
}
