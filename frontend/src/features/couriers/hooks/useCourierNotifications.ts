"use client";

import { useEffect } from "react";
import { createCourierWebSocketTicket } from "../api/courier.api";

function getCourierWsUrl(ticket: string): string {
  const apiUrl = new URL(
    process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000/api/v1",
    typeof window !== "undefined" ? window.location.href : "http://localhost"
  );
  apiUrl.protocol = apiUrl.protocol === "https:" ? "wss:" : "ws:";
  apiUrl.pathname = `${apiUrl.pathname.replace(/\/$/, "")}/couriers/courier/ws`;
  apiUrl.search = new URLSearchParams({ ticket }).toString();
  return apiUrl.toString();
}

export function useCourierNotifications(onChange: (message?: string) => void) {
  useEffect(() => {
    let disposed = false;
    let attempts = 0;
    let timer: ReturnType<typeof setTimeout>;
    let socket: WebSocket | undefined;

    function retry() {
      if (disposed) return;
      timer = setTimeout(connect, Math.min(1000 * 2 ** attempts++, 16000));
    }

    async function connect() {
      try {
        const { ticket } = await createCourierWebSocketTicket();
        if (disposed) return;
        socket = new WebSocket(getCourierWsUrl(ticket));
        socket.onopen = () => {
          attempts = 0;
          onChange(); // Recover events missed before connection or during an outage.
        };
        socket.onmessage = ({ data }) => {
          try {
            const message = JSON.parse(data);
            if (message?.type === "PARCEL_STATUS_CHANGED" && typeof message.data?.tracking_id === "string" && typeof message.data.new_status === "string") {
              onChange(`${message.data.tracking_id} · ${message.data.new_status.replaceAll("_", " ")}`);
            } else if (message?.type === "COURIER_ASSIGNMENTS_CHANGED") {
              onChange("Your assigned deliveries have changed.");
            }
          } catch {
            // Ignore frames outside the notification protocol.
          }
        };
        socket.onerror = () => socket?.close();
        socket.onclose = retry;
      } catch {
        retry();
      }
    }

    void connect();
    return () => {
      disposed = true;
      clearTimeout(timer);
      if (socket) {
        socket.onopen = socket.onmessage = socket.onclose = socket.onerror = null;
        socket.close();
      }
    };
  }, [onChange]);
}
