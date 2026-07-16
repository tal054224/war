import { useReducer, useEffect, useCallback } from 'react';
import { createControlState, reduceControl } from '../store/simControlStore';

/**
 * useSimControls — binds the pure simControlStore to React and the control API.
 *
 * Control clicks apply an optimistic transition immediately, then the store
 * reconciles against the authoritative server status (delivered over the
 * WebSocket via `status`) and against each control endpoint's response, rolling
 * back visibly on failure. The returned `control` object is what the UI renders.
 */
export function useSimControls({ status, connected, api }) {
  const [control, dispatch] = useReducer(reduceControl, undefined, () =>
    createControlState({ status: status ?? 'paused' })
  );

  // Reconcile against the authoritative status pushed by the server.
  useEffect(() => {
    if (status) {
      dispatch({ type: 'AUTHORITATIVE', status });
    }
  }, [status]);

  // Track true WebSocket health.
  useEffect(() => {
    dispatch({ type: 'CONNECTION_CHANGED', connected });
  }, [connected]);

  const start = useCallback(
    async (intervalSeconds) => {
      dispatch({ type: 'CONTROL_REQUESTED', control: 'start', interval: intervalSeconds });
      const res = await api.startSimulation(intervalSeconds);
      if (!res || res.error) {
        dispatch({ type: 'CONTROL_FAILED', control: 'start' });
      } else {
        dispatch({
          type: 'AUTHORITATIVE',
          status: res.status,
          interval: res.tick_interval_seconds,
        });
      }
    },
    [api]
  );

  const stop = useCallback(async () => {
    dispatch({ type: 'CONTROL_REQUESTED', control: 'stop' });
    const res = await api.stopSimulation();
    if (!res || res.error) {
      dispatch({ type: 'CONTROL_FAILED', control: 'stop' });
    } else {
      dispatch({ type: 'AUTHORITATIVE', status: res.status });
    }
  }, [api]);

  const step = useCallback(async () => {
    dispatch({ type: 'CONTROL_REQUESTED', control: 'step' });
    const res = await api.advanceTick();
    if (!res || res.error) {
      dispatch({ type: 'CONTROL_FAILED', control: 'step' });
    } else {
      dispatch({ type: 'AUTHORITATIVE', status: res.status ?? 'paused' });
    }
  }, [api]);

  const setInterval = useCallback((intervalSeconds) => {
    dispatch({ type: 'CONTROL_REQUESTED', control: 'interval', interval: intervalSeconds });
  }, []);

  return { control, start, stop, step, setInterval };
}
