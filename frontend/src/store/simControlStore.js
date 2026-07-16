/**
 * simControlStore — pure, framework-agnostic reducer for optimistic sim controls.
 *
 * The store is the single source of truth for what the sim-control UI shows.
 * Control actions (start/stop/step/interval) apply an *optimistic* transition
 * immediately, then reconcile against authoritative messages (the WebSocket
 * full_state and control-endpoint acks). A failed control rolls the optimistic
 * state back to the last authoritative snapshot.
 */

export function createControlState({ status = 'paused', interval = 30 } = {}) {
  return {
    status,
    interval,
    pending: null,
    connected: false,
    confirmed: { status, interval },
  };
}

export function reduceControl(state, action) {
  switch (action.type) {
    case 'CONTROL_REQUESTED': {
      if (action.control === 'start') {
        return {
          ...state,
          status: 'running',
          interval: action.interval ?? state.interval,
          pending: 'start',
        };
      }
      if (action.control === 'stop') {
        return { ...state, status: 'paused', pending: 'stop' };
      }
      if (action.control === 'interval') {
        return {
          ...state,
          interval: action.interval ?? state.interval,
          pending: 'interval',
        };
      }
      if (action.control === 'step') {
        return { ...state, pending: 'step' };
      }
      return state;
    }
    case 'CONTROL_FAILED': {
      return {
        ...state,
        status: state.confirmed.status,
        interval: state.confirmed.interval,
        pending: null,
      };
    }
    case 'AUTHORITATIVE': {
      const confirmed = {
        status: action.status ?? state.confirmed.status,
        interval: action.interval ?? state.confirmed.interval,
      };
      return {
        ...state,
        status: confirmed.status,
        interval: confirmed.interval,
        pending: null,
        confirmed,
      };
    }
    case 'CONNECTION_CHANGED': {
      return { ...state, connected: !!action.connected };
    }
    default:
      return state;
  }
}
