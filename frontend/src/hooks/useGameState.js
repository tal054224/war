import { useState, useEffect, useRef, useCallback } from 'react';

const WS_URL = 'ws://localhost:8000/ws/game-state';
const REST_URL = 'http://localhost:8000/api/game-state';

const RECONNECT_BASE_DELAY = 1000;
const RECONNECT_MAX_DELAY = 30000;

export function useGameState() {
  const [gameState, setGameState] = useState(null);
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState(null);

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
      };

      ws.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data);
          if (message.type === 'full_state') {
            setGameState(message.data);
          } else if (message.type === 'partial_update') {
            // TODO: Handle incremental updates
            setGameState((prev) => ({ ...prev, ...message.data }));
          }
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

  return { gameState, connected, error };
}
