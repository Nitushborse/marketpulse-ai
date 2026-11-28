import { useEffect, useRef, useState } from "react";
import type { SummaryDetail } from "../types/marketpulse";

export type WsStatus = "connecting" | "connected" | "disconnected";

interface UseSummaryStreamOptions {
  onNewSummary: (summary: SummaryDetail) => void;
  onPipelineStateChange?: (running: boolean, lastRunAt?: string | null) => void;
}

export function useSummaryStream({
  onNewSummary,
  onPipelineStateChange,
}: UseSummaryStreamOptions): WsStatus {
  const [status, setStatus] = useState<WsStatus>("connecting");
  const callbacksRef = useRef({ onNewSummary, onPipelineStateChange });
  callbacksRef.current = { onNewSummary, onPipelineStateChange };

  useEffect(() => {
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let pingTimer: number | null = null;
    let unmounted = false;

    const connect = () => {
      if (unmounted) return;
      setStatus("connecting");

      const proto = window.location.protocol === "https:" ? "wss" : "ws";
      const wsUrl =
        import.meta.env.VITE_WS_URL || `${proto}://${window.location.host}/ws/summaries`;

      ws = new WebSocket(wsUrl);

      ws.onopen = () => {
        setStatus("connected");
        pingTimer = window.setInterval(() => {
          if (ws?.readyState === WebSocket.OPEN) {
            ws.send("ping");
          }
        }, 25000);
      };

      ws.onmessage = (event) => {
        try {
          const payload = JSON.parse(event.data);
          if (payload.event === "new_summary" && payload.data) {
            callbacksRef.current.onNewSummary(payload.data as SummaryDetail);
          } else if (payload.event === "pipeline_status" && payload.data) {
            callbacksRef.current.onPipelineStateChange?.(
              Boolean(payload.data.running),
              payload.data.last_run_at ?? null
            );
          } else if (payload.event === "connected" && payload.data) {
            callbacksRef.current.onPipelineStateChange?.(
              Boolean(payload.data.pipeline_running),
              payload.data.last_run_at ?? null
            );
          }
        } catch {
          // Ignore non-JSON frames
        }
      };

      ws.onclose = () => {
        setStatus("disconnected");
        if (pingTimer) window.clearInterval(pingTimer);
        if (!unmounted) {
          reconnectTimer = window.setTimeout(connect, 3000);
        }
      };

      ws.onerror = () => {
        ws?.close();
      };
    };

    connect();

    return () => {
      unmounted = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      if (pingTimer) window.clearInterval(pingTimer);
      ws?.close();
    };
  }, []);

  return status;
}