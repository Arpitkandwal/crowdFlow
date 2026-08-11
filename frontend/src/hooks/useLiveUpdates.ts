import { useEffect, useRef, useState } from "react";
import type { WsEnvelope } from "../types";

export type ConnectionStatus = "connecting" | "open" | "closed" | "unavailable";

/**
 * Connects to the backend's WebSocket live-update channel. Falls back to
 * marking the connection "unavailable" (never silently pretending data is
 * fresh) if the socket cannot be established — the UI is responsible for
 * showing a "Stale data" / "Live connection lost" indicator when status
 * isn't "open", and callers should poll REST endpoints as a fallback.
 */
export function useLiveUpdates(onEvent: (event: WsEnvelope) => void) {
  const [status, setStatus] = useState<ConnectionStatus>("connecting");
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  useEffect(() => {
    let socket: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let cancelled = false;

    function connect() {
      if (cancelled) return;
      const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
      const url = `${protocol}//${window.location.host}/api/v1/ws/updates`;
      setStatus("connecting");
      try {
        socket = new WebSocket(url);
      } catch {
        setStatus("unavailable");
        return;
      }

      socket.onopen = () => setStatus("open");
      socket.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data) as WsEnvelope;
          onEventRef.current(data);
        } catch {
          // ignore malformed frames rather than crashing the dashboard
        }
      };
      socket.onclose = () => {
        setStatus("closed");
        if (!cancelled) {
          reconnectTimer = setTimeout(connect, 3000);
        }
      };
      socket.onerror = () => {
        socket?.close();
      };
    }

    connect();

    return () => {
      cancelled = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      socket?.close();
    };
  }, []);

  return status;
}
