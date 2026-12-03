import { useEffect, useRef, useState } from 'react';
import { apiUrl, getStoredToken, wsUrl } from './api';

export type TransportMode = 'websocket' | 'sse' | 'polling';

export interface TrackingEvent {
  event_id?: string;
  dedup_key?: string;
  type: string;
  complaint_id?: number | null;
  incident_id?: number | null;
  timestamp?: string;
}

/**
 * Connects to live tracking via WebSocket first, falls back to SSE on failure,
 * and falls back to periodic polling if neither live stream stays connected.
 */
export function useRealtimeTracking(
  enabled: boolean,
  onEvent: (ev: TrackingEvent) => void
): { mode: TransportMode; lastEventAt: string | null } {
  const [mode, setMode] = useState<TransportMode>('polling');
  const [lastEventAt, setLastEventAt] = useState<string | null>(null);
  const onEventRef = useRef(onEvent);

  useEffect(() => {
    onEventRef.current = onEvent;
  }, [onEvent]);

  useEffect(() => {
    if (!enabled) return;
    const token = getStoredToken();
    if (!token) return;

    let closed = false;
    let ws: WebSocket | null = null;
    let es: EventSource | null = null;
    let pollTimer: ReturnType<typeof setInterval> | null = null;
    let pingTimer: ReturnType<typeof setInterval> | null = null;

    const seenIds = new Set<string>();
    const recentDedup = new Map<string, number>();

    const dispatchUnique = (parsed: TrackingEvent) => {
      if (closed) return;
      if (parsed.type === 'pong' || parsed.type === 'connected') return;
      if (parsed.event_id) {
        if (seenIds.has(parsed.event_id)) return;
        seenIds.add(parsed.event_id);
        if (seenIds.size > 300) {
          const oldest = seenIds.values().next().value;
          if (oldest) seenIds.delete(oldest);
        }
      }
      if (parsed.dedup_key) {
        const nowMs = Date.now();
        const prevMs = recentDedup.get(parsed.dedup_key) || 0;
        if (nowMs - prevMs < 1500) return;
        recentDedup.set(parsed.dedup_key, nowMs);
        if (recentDedup.size > 150) {
          const firstKey = recentDedup.keys().next().value;
          if (firstKey) recentDedup.delete(firstKey);
        }
      }
      setLastEventAt(parsed.timestamp || new Date().toISOString());
      onEventRef.current(parsed);
    };

    const startPolling = () => {
      if (closed) return;
      setMode('polling');
      if (!pollTimer) {
        pollTimer = setInterval(() => {
          onEventRef.current({ type: 'poll_refresh' });
        }, 12000);
      }
    };

    const startSSE = () => {
      if (closed || typeof EventSource === 'undefined') {
        startPolling();
        return;
      }
      try {
        es = new EventSource(apiUrl(`/api/tracking/stream?token=${encodeURIComponent(token)}`));
        es.onopen = () => {
          if (!closed) setMode('sse');
        };
        es.onmessage = (msg) => {
          if (closed) return;
          try {
            const parsed = JSON.parse(msg.data) as TrackingEvent;
            dispatchUnique(parsed);
          } catch {
            // ignore keepalive parse
          }
        };
        es.onerror = () => {
          es?.close();
          es = null;
          startPolling();
        };
      } catch {
        startPolling();
      }
    };

    try {
      ws = new WebSocket(wsUrl(`/api/ws/tracking?token=${encodeURIComponent(token)}`));
      let opened = false;
      ws.onopen = () => {
        opened = true;
        if (!closed) setMode('websocket');
        pingTimer = setInterval(() => {
          if (ws?.readyState === WebSocket.OPEN) {
            ws.send('ping');
          }
        }, 25000);
      };
      ws.onmessage = (msg) => {
        if (closed) return;
        try {
          const parsed = JSON.parse(msg.data) as TrackingEvent;
          dispatchUnique(parsed);
        } catch {
          // ignore invalid frame
        }
      };
      ws.onerror = () => {
        if (!opened) {
          ws?.close();
          startSSE();
        }
      };
      ws.onclose = () => {
        if (pingTimer) clearInterval(pingTimer);
        if (!closed) {
          if (!opened) startSSE();
          else startPolling();
        }
      };
    } catch {
      startSSE();
    }

    return () => {
      closed = true;
      if (pingTimer) clearInterval(pingTimer);
      if (pollTimer) clearInterval(pollTimer);
      ws?.close();
      es?.close();
    };
  }, [enabled]);

  return { mode, lastEventAt };
}
