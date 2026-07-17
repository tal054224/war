import { describe, it, expect } from 'vitest';
import { deriveAgentInspector } from './agentInspectorStore';

const memories = [
  { memory_id: 1, tick_created: 1, type: 'observation', description: 'enemy east' },
  { memory_id: 2, tick_created: 2, type: 'plan', description: 'hold the line' },
  { memory_id: 3, tick_created: 2, type: 'reflection', description: 'we are stretched' },
  { memory_id: 4, tick_created: 5, type: 'observation', description: 'future obs' },
];

const intel = [
  { report_id: 1, tick_published: 1, classification_level: 1, content: 'public news' },
  { report_id: 2, tick_published: 2, classification_level: 4, content: 'secret plans' },
  { report_id: 3, tick_published: 6, classification_level: 1, content: 'future news' },
];

describe('deriveAgentInspector — memory stream as of a scrubbed tick', () => {
  it('includes only memories created at or before the scrub tick', () => {
    const view = deriveAgentInspector({ scrubTick: 2, memories });
    const ids = view.memoryStream.map((m) => m.memory_id);
    expect(ids).toEqual([1, 2, 3]);
  });
});

describe('deriveAgentInspector — plan/reasoning and reflections', () => {
  it('separates plans and reflections from the in-scope memory stream', () => {
    const view = deriveAgentInspector({ scrubTick: 5, memories });
    expect(view.plans.map((m) => m.memory_id)).toEqual([2]);
    expect(view.reflections.map((m) => m.memory_id)).toEqual([3]);
  });

  it('excludes future plans/reflections beyond the scrub tick', () => {
    const late = [
      ...memories,
      { memory_id: 6, tick_created: 9, type: 'plan', description: 'later plan' },
    ];
    const view = deriveAgentInspector({ scrubTick: 3, memories: late });
    expect(view.plans.map((m) => m.memory_id)).toEqual([2]);
  });
});

describe('deriveAgentInspector — intel, clearance-gated in spectator, ungated in god-mode', () => {
  it('includes only reports published at or before the scrub tick', () => {
    const view = deriveAgentInspector({ scrubTick: 3, agentClearance: 5, intel, godMode: true });
    expect(view.intel.map((r) => r.report_id).sort()).toEqual([1, 2]);
  });

  it('hides reports above the agent clearance in spectator view', () => {
    const view = deriveAgentInspector({ scrubTick: 3, agentClearance: 2, intel, godMode: false });
    expect(view.intel.map((r) => r.report_id)).toEqual([1]);
  });

  it('shows over-clearance reports in god-mode', () => {
    const view = deriveAgentInspector({ scrubTick: 3, agentClearance: 2, intel, godMode: true });
    expect(view.intel.map((r) => r.report_id).sort()).toEqual([1, 2]);
  });
});

describe('deriveAgentInspector — prompt/response only in god-mode', () => {
  const reasoning = { prompt: 'the exact prompt', response: 'the raw response' };

  it('exposes reasoning in god-mode', () => {
    const view = deriveAgentInspector({ scrubTick: 3, reasoning, godMode: true });
    expect(view.reasoning).toEqual(reasoning);
  });

  it('hides reasoning in spectator view', () => {
    const view = deriveAgentInspector({ scrubTick: 3, reasoning, godMode: false });
    expect(view.reasoning).toBeNull();
  });
});

describe('deriveAgentInspector — invoked tool calls only in god-mode', () => {
  const reasoning = {
    prompt: 'p',
    response: 'r',
    tool_calls: [
      { name: 'get_strategic_map', args: {} },
      { name: 'issue_directive', args: { target_general_id: 'blue_general' } },
    ],
  };

  it('exposes the invoked tool calls in god-mode', () => {
    const view = deriveAgentInspector({ scrubTick: 3, reasoning, godMode: true });
    expect(view.toolCalls.map((c) => c.name)).toEqual([
      'get_strategic_map',
      'issue_directive',
    ]);
  });

  it('hides tool calls in spectator view', () => {
    const view = deriveAgentInspector({ scrubTick: 3, reasoning, godMode: false });
    expect(view.toolCalls).toEqual([]);
  });

  it('defaults to an empty list when no reasoning is present', () => {
    const view = deriveAgentInspector({ scrubTick: 3, godMode: true });
    expect(view.toolCalls).toEqual([]);
  });
});
