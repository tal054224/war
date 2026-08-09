import { useState, useEffect, useRef, useCallback, useReducer, useMemo } from 'react';
import {
  createTimeTravelState,
  reduceTimeTravel,
  deriveWorld,
  isLive as ttIsLive,
  tickBounds,
  scrubTick,
} from '../store/timeTravelStore';

const WS_URL = 'ws://localhost:8000/ws/game-state';
const REST_URL = 'http://localhost:8000/api/game-state';
const API_URL = 'http://localhost:8000/api';

const RECONNECT_BASE_DELAY = 1000;
const RECONNECT_MAX_DELAY = 30000;

export function useGameState() {
  const [gameState, setGameState] = useState(null);
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState(null);

  // Time-travel store: the single source of truth for the world derived from the
  // event stream. Hydrated once per connection (snapshot + backlog), then fed
  // live Events. Scrubbing is preserved across live updates (pinned-in-past).
  const [ttState, ttDispatch] = useReducer(
    reduceTimeTravel,
    undefined,
    createTimeTravelState
  );
  const snapshotRef = useRef(null);
  const hydratedRef = useRef(false);

  const wsRef = useRef(null);
  const reconnectAttempt = useRef(0);
  const reconnectTimer = useRef(null);

  const connect = useCallback(() => {
    // Clean up any existing connection
    if (wsRef.current) {
      wsRef.current.close();
    }

    try {
      const ws = new WebSocket(WS_URL);
      wsRef.current = ws;

      ws.onopen = () => {
        setConnected(true);
        setError(null);
        reconnectAttempt.current = 0;
        // A fresh connection re-hydrates the time-travel store from scratch.
        hydratedRef.current = false;
        snapshotRef.current = null;
      };

      ws.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data);
          if (message.type === 'full_state') {
            setGameState(message.data);
            snapshotRef.current = message.data;
            // Hydrate the store's snapshot only on the initial connect snapshot;
            // subsequent per-tick full_state broadcasts must not reset the scrub.
            if (!hydratedRef.current) {
              ttDispatch({ type: 'HYDRATE', snapshot: message.data, events: [] });
            }
          } else if (message.type === 'partial_update') {
            setGameState((prev) => ({ ...prev, ...message.data }));
          } else if (message.type === 'event_backlog') {
            if (!hydratedRef.current) {
              ttDispatch({
                type: 'HYDRATE',
                snapshot: snapshotRef.current,
                events: message.events ?? [],
              });
              hydratedRef.current = true;
            } else {
              for (const ev of message.events ?? []) {
                ttDispatch({ type: 'EVENT', event: ev });
              }
            }
          } else if (message.type === 'event') {
            ttDispatch({ type: 'EVENT', event: message });
          } else if (message.type === 'snapshot') {
            // Authoritative per-tick world snapshot (ADR 0001). Keep the latest
            // snapshot handy for panels; the scrub position is untouched so an
            // in-progress investigation isn't yanked to the present.
            snapshotRef.current = message.world ?? snapshotRef.current;
          }
          // tick_started / tick_completed / status_changed are lifecycle-only;
          // world changes ride on the individual Events above.
        } catch (parseError) {
          console.error('[WS] Failed to parse message:', parseError);
        }
      };

      ws.onclose = (event) => {
        setConnected(false);
        wsRef.current = null;

        if (!event.wasClean) {
          scheduleReconnect();
        }
      };

      ws.onerror = () => {
        setError('WebSocket connection failed');
        // Fallback to REST
        fetchRestFallback();
      };
    } catch (err) {
      setError('Failed to create WebSocket connection');
      fetchRestFallback();
    }
  }, []);

  const scheduleReconnect = useCallback(() => {
    const delay = Math.min(
      RECONNECT_BASE_DELAY * Math.pow(2, reconnectAttempt.current),
      RECONNECT_MAX_DELAY
    );
    reconnectAttempt.current += 1;

    reconnectTimer.current = setTimeout(() => {
      connect();
    }, delay);
  }, [connect]);

  const fetchRestFallback = useCallback(async () => {
    try {
      const response = await fetch(REST_URL);
      if (response.ok) {
        const data = await response.json();
        setGameState(data);
        setError(null);
      }
    } catch (fetchError) {
      console.error('[REST] Fallback fetch failed:', fetchError);
      setError('Could not connect to server');
    }
  }, []);

  useEffect(() => {
    connect();

    return () => {
      if (wsRef.current) {
        wsRef.current.close();
      }
      if (reconnectTimer.current) {
        clearTimeout(reconnectTimer.current);
      }
    };
  }, [connect]);

  // --- Simulation Control API ---

  const advanceTick = useCallback(async (featureFlags = null) => {
    try {
      const options = featureFlags
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(featureFlags) }
        : { method: 'POST' };
      const res = await fetch(`${API_URL}/advance-tick`, options);
      return await res.json();
    } catch (err) {
      console.error('[API] advance-tick failed:', err);
      return null;
    }
  }, []);

  const startSimulation = useCallback(async (intervalSeconds = 30, featureFlags = null) => {
    try {
      const body = { tick_interval_seconds: intervalSeconds };
      if (featureFlags) body.feature_flags = featureFlags;
      const res = await fetch(`${API_URL}/start-simulation`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      return await res.json();
    } catch (err) {
      console.error('[API] start-simulation failed:', err);
      return null;
    }
  }, []);

  const fetchFeatureFlags = useCallback(async () => {
    try {
      const res = await fetch(`${API_URL}/feature-flags`);
      if (!res.ok) return null;
      return await res.json();
    } catch (err) {
      console.error('[API] fetch feature-flags failed:', err);
      return null;
    }
  }, []);

  const stopSimulation = useCallback(async () => {
    try {
      const res = await fetch(`${API_URL}/stop-simulation`, { method: 'POST' });
      return await res.json();
    } catch (err) {
      console.error('[API] stop-simulation failed:', err);
      return null;
    }
  }, []);

  const fetchAgentMemories = useCallback(async (agentId, limit = 50, upToTick) => {
    try {
      const tickParam = upToTick != null ? `&up_to_tick=${upToTick}` : '';
      const res = await fetch(
        `${API_URL}/agent/${agentId}/memories?limit=${limit}${tickParam}`
      );
      return await res.json();
    } catch (err) {
      console.error('[API] fetch memories failed:', err);
      return null;
    }
  }, []);

  // God-mode Agent Inspector (#6): the exact prompt + raw LLM response persisted
  // for an agent at a tick. 404 (no reasoning yet) resolves to null.
  const fetchAgentReasoning = useCallback(async (agentId, tick) => {
    try {
      const res = await fetch(`${API_URL}/agent/${agentId}/reasoning/${tick}`);
      if (!res.ok) return null;
      return await res.json();
    } catch (err) {
      console.error('[API] fetch reasoning failed:', err);
      return null;
    }
  }, []);

  // Intel reports an agent received up to a tick, returned ungated; the store
  // gates by clearance in spectator view and shows everything in god-mode (#6).
  const fetchAgentIntel = useCallback(async (agentId, tick) => {
    try {
      const qs = tick != null ? `?tick=${tick}` : '';
      const res = await fetch(`${API_URL}/agent/${agentId}/intel${qs}`);
      if (!res.ok) return null;
      return await res.json();
    } catch (err) {
      console.error('[API] fetch intel failed:', err);
      return null;
    }
  }, []);

  // Load a past tick's persisted world snapshot so the timeline can reconstruct
  // that tick without folding the whole event stream from 0 (per ADR 0001 / #4).
  const fetchSnapshot = useCallback(async (tick) => {
    try {
      const res = await fetch(`${API_URL}/snapshot/${tick}`);
      if (!res.ok) return null;
      return await res.json();
    } catch (err) {
      console.error('[API] fetch snapshot failed:', err);
      return null;
    }
  }, []);

  // Load the Event stream for a tick range to apply on top of a snapshot.
  const fetchEvents = useCallback(async (fromTick = 0, toTick) => {
    try {
      const qs =
        toTick != null
          ? `?from_tick=${fromTick}&to_tick=${toTick}`
          : `?from_tick=${fromTick}`;
      const res = await fetch(`${API_URL}/events${qs}`);
      if (!res.ok) return null;
      return await res.json();
    } catch (err) {
      console.error('[API] fetch events failed:', err);
      return null;
    }
  }, []);

  // God-mode raw DB explorer (#7): the list of browsable tables and a generic
  // read-only read of any of them, scoped to the scrub tick so raw rows line up
  // with the moment being investigated.
  const fetchTables = useCallback(async () => {
    try {
      const res = await fetch(`${API_URL}/tables`);
      if (!res.ok) return null;
      return await res.json();
    } catch (err) {
      console.error('[API] fetch tables failed:', err);
      return null;
    }
  }, []);

  const fetchTable = useCallback(async (table, tick) => {
    try {
      const qs = tick != null ? `?tick=${tick}` : '';
      const res = await fetch(`${API_URL}/table/${table}${qs}`);
      if (!res.ok) return null;
      return await res.json();
    } catch (err) {
      console.error('[API] fetch table failed:', err);
      return null;
    }
  }, []);

  const fetchDiffusion = useCallback(
    async (query, { method = 'keyword', threshold = 0.6, toTick, fromTick = 0, seedMemoryId } = {}) => {
      try {
        const params = new URLSearchParams();
        if (query) params.set('query', query);
        if (seedMemoryId != null) params.set('seed_memory_id', String(seedMemoryId));
        params.set('method', method);
        params.set('threshold', String(threshold));
        params.set('from_tick', String(fromTick));
        if (toTick != null) params.set('to_tick', String(toTick));
        const res = await fetch(`${API_URL}/research/diffusion?${params.toString()}`);
        if (!res.ok) return null;
        return await res.json();
      } catch (err) {
        console.error('[API] fetch diffusion failed:', err);
        return null;
      }
    },
    []
  );

  const fetchInterviewQuestions = useCallback(async () => {
    try {
      const res = await fetch(`${API_URL}/research/interview/questions`);
      if (!res.ok) return null;
      return await res.json();
    } catch (err) {
      console.error('[API] fetch interview questions failed:', err);
      return null;
    }
  }, []);

  const runInterview = useCallback(async ({ questions, agentIds, label } = {}) => {
    try {
      const res = await fetch(`${API_URL}/research/interview`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ questions, agent_ids: agentIds, label }),
      });
      if (!res.ok) return null;
      return await res.json();
    } catch (err) {
      console.error('[API] run interview failed:', err);
      return null;
    }
  }, []);

  const fetchInterviewBatches = useCallback(async () => {
    try {
      const res = await fetch(`${API_URL}/research/interviews`);
      if (!res.ok) return null;
      return await res.json();
    } catch (err) {
      console.error('[API] fetch interview batches failed:', err);
      return null;
    }
  }, []);

  const fetchInterviewBatch = useCallback(async (batchId) => {
    try {
      const res = await fetch(`${API_URL}/research/interviews/${batchId}`);
      if (!res.ok) return null;
      return await res.json();
    } catch (err) {
      console.error('[API] fetch interview batch failed:', err);
      return null;
    }
  }, []);

  // Derived, time-traveled world — a drop-in replacement for the raw gameState
  // that reflects the current scrub position.
  //
  // At the live edge the world is folded from the event stream. When scrubbed
  // into the past we instead render that tick's persisted per-tick snapshot,
  // which reconstructs the exact world as of that tick — unit positions AND
  // combat-effectiveness/status, sector control, and faction stats (morale /
  // resources) — none of which the event fold rewinds (per ADR 0001 / #4, and
  // PRD stories 11 & 16). Static fields (connections) come from the hydrated
  // snapshot. While a past snapshot is loading we fall back to the folded world.
  const atLiveEdge = ttIsLive(ttState);
  const currentScrubTick = scrubTick(ttState);
  const [scrubWorld, setScrubWorld] = useState(null);

  useEffect(() => {
    // Only fetch when scrubbed into the past. We don't clear scrubWorld at the
    // live edge (the memo ignores it there), which both avoids a synchronous
    // setState and lets a re-scrub to the same tick reuse the cached snapshot.
    if (atLiveEdge) return undefined;
    let cancelled = false;
    fetchSnapshot(currentScrubTick).then((snap) => {
      if (cancelled || !snap) return;
      setScrubWorld({ tick: snap.tick, ...snap.world });
    });
    return () => {
      cancelled = true;
    };
  }, [atLiveEdge, currentScrubTick, fetchSnapshot]);

  const world = useMemo(() => {
    if (!ttState.snapshot) return gameState;
    const derived = deriveWorld(ttState);
    if (!atLiveEdge && scrubWorld && scrubWorld.tick === derived.tick) {
      // Accurate reconstruction from the tick's own snapshot; keep the folded
      // combat markers for that moment and the connections from hydration.
      return { ...ttState.snapshot, ...scrubWorld, combats: derived.combats };
    }
    return { ...ttState.snapshot, ...derived };
  }, [ttState, gameState, atLiveEdge, scrubWorld]);

  const scrubTo = useCallback((index) => {
    ttDispatch({ type: 'SCRUB_TO', index });
  }, []);

  const scrubToTick = useCallback((tick) => {
    ttDispatch({ type: 'SCRUB_TO_TICK', tick });
  }, []);

  const stepTick = useCallback((delta) => {
    ttDispatch({ type: 'STEP_TICK', delta });
  }, []);

  const jumpToLatest = useCallback(() => {
    ttDispatch({ type: 'JUMP_TO_LATEST' });
  }, []);

  // --- Replay: play/pause + speed drive within-tick event animation ---
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const live = ttIsLive(ttState);

  const play = useCallback(() => setPlaying(true), []);
  const pause = useCallback(() => setPlaying(false), []);
  const togglePlay = useCallback(() => setPlaying((p) => !p), []);

  // Replay only advances while playing and still pinned in the past; once we
  // reach the live edge there is nothing left to animate.
  const replaying = playing && !live;

  useEffect(() => {
    if (!replaying) return undefined;
    const id = setInterval(() => {
      ttDispatch({ type: 'STEP_EVENT', delta: 1 });
      // This step catches up to the live edge: stop replaying so a subsequent
      // manual step doesn't get auto-resumed forward.
      if (ttState.scrub === null || ttState.scrub >= ttState.events.length - 1) {
        setPlaying(false);
      }
    }, Math.max(120, 1000 / speed));
    return () => clearInterval(id);
  }, [replaying, speed, ttState.scrub, ttState.events.length]);

  const bounds = tickBounds(ttState);
  const timeline = {
    world,
    events: ttState.events,
    eventCount: ttState.events.length,
    scrub: ttState.scrub,
    isLive: live,
    currentTick: scrubTick(ttState),
    firstTick: bounds.firstTick,
    lastTick: bounds.lastTick,
    playing: replaying,
    speed,
    scrubTo,
    scrubToTick,
    stepTick,
    play,
    pause,
    togglePlay,
    setSpeed,
    jumpToLatest,
  };

  return {
    gameState,
    world,
    timeline,
    connected,
    error,
    advanceTick,
    startSimulation,
    stopSimulation,
    fetchAgentMemories,
    fetchAgentReasoning,
    fetchAgentIntel,
    fetchSnapshot,
    fetchEvents,
    fetchTables,
    fetchTable,
    fetchFeatureFlags,
    fetchDiffusion,
    fetchInterviewQuestions,
    runInterview,
    fetchInterviewBatches,
    fetchInterviewBatch,
  };
}
