import { describe, it, expect } from 'vitest';
import {
  deriveDiffusionSeries,
  deriveDiffusionTable,
  deriveInterviewMatrix,
  interviewCallCount,
  normalizeInterviewQuestions,
} from './researchStore';

describe('deriveDiffusionSeries', () => {
  it('returns empty state for missing/empty payloads', () => {
    expect(deriveDiffusionSeries(null).hasData).toBe(false);
    expect(deriveDiffusionSeries({ timeline: [] }).hasData).toBe(false);
  });

  it('maps timeline to overall + per-faction fractions', () => {
    const payload = {
      timeline: [
        { tick: 0, aware_fraction: 0, by_faction_fraction: { blue: 0, red: 0 } },
        { tick: 1, aware_fraction: 0.5, by_faction_fraction: { blue: 1, red: 0 } },
      ],
    };
    const { points, maxTick, hasData } = deriveDiffusionSeries(payload);
    expect(hasData).toBe(true);
    expect(maxTick).toBe(1);
    expect(points[1]).toEqual({ tick: 1, overall: 0.5, blue: 1, red: 0 });
  });

  it('defaults missing faction fractions to 0', () => {
    const payload = { timeline: [{ tick: 0, aware_fraction: 0.3 }] };
    expect(deriveDiffusionSeries(payload).points[0]).toEqual({
      tick: 0,
      overall: 0.3,
      blue: 0,
      red: 0,
    });
  });
});

describe('deriveDiffusionTable', () => {
  it('sorts aware by first_tick and keeps unaware', () => {
    const payload = {
      first_exposure: [
        { agent_id: 'b', first_tick: 3 },
        { agent_id: 'a', first_tick: 1 },
      ],
      unaware: [{ agent_id: 'c' }],
    };
    const { aware, unaware } = deriveDiffusionTable(payload);
    expect(aware.map((a) => a.agent_id)).toEqual(['a', 'b']);
    expect(unaware).toHaveLength(1);
  });

  it('handles empty payload', () => {
    const { aware, unaware } = deriveDiffusionTable(null);
    expect(aware).toEqual([]);
    expect(unaware).toEqual([]);
  });
});

describe('deriveInterviewMatrix', () => {
  it('pivots answers into a question x agent matrix', () => {
    const batch = {
      results: [
        {
          agent_id: 'blue_pm',
          role: 'pm',
          faction_id: 'blue',
          answers: [
            { question_id: 'q1', category: 'c', question: 'Who?', answer: 'PM' },
            { question_id: 'q2', category: 'p', question: 'Next?', answer: 'Attack' },
          ],
        },
        {
          agent_id: 'red_pm',
          role: 'pm',
          faction_id: 'red',
          answers: [{ question_id: 'q1', category: 'c', question: 'Who?', answer: 'Enemy PM' }],
        },
      ],
    };
    const { agents, rows } = deriveInterviewMatrix(batch);
    expect(agents.map((a) => a.agent_id)).toEqual(['blue_pm', 'red_pm']);
    expect(rows).toHaveLength(2);
    expect(rows[0].cells).toEqual({ blue_pm: 'PM', red_pm: 'Enemy PM' });
    // missing answer for red_pm on q2 -> ''
    expect(rows[1].cells).toEqual({ blue_pm: 'Attack', red_pm: '' });
  });

  it('handles empty batch', () => {
    expect(deriveInterviewMatrix(null)).toEqual({ agents: [], rows: [] });
  });
});

describe('interviewCallCount', () => {
  it('multiplies questions by agents', () => {
    expect(interviewCallCount([1, 2, 3], ['a', 'b'])).toBe(6);
    expect(interviewCallCount([], [])).toBe(0);
    expect(interviewCallCount(undefined, undefined)).toBe(0);
  });
});

describe('normalizeInterviewQuestions', () => {
  it('fills defaults and trims fields', () => {
    expect(
      normalizeInterviewQuestions([
        { id: ' q1 ', category: ' custom ', text: '  Who are you?  ' },
        { text: 'What now?' },
      ])
    ).toEqual([
      { id: 'q1', category: 'custom', text: 'Who are you?' },
      { id: 'custom_2', category: 'custom', text: 'What now?' },
    ]);
  });

  it('handles empty input', () => {
    expect(normalizeInterviewQuestions()).toEqual([]);
  });
});
