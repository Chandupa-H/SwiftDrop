"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import type { MerchantOrder } from "../types";
import { NotificationsPopover } from "@/components/dashboard/shell/dashboard-topbar";

const SEEN_STORAGE_KEY = "nexdrop_merchant_seen_notifications";

const ALERT_STATUS_PREFIX: Partial<Record<MerchantOrder["status"], string>> = {
  failed: "Delivery Failed",
  out_for_delivery: "Out for Delivery",
  in_transit: "In Transit",
  picked_up: "Picked Up",
};

function formatOrderAlert(order: MerchantOrder): AlertItem | null {
  const prefix = ALERT_STATUS_PREFIX[order.status];
  if (!prefix) return null;
  const detail =
    order.status === "failed"
      ? `${order.recipientName}${order.failureReason ? ` — ${order.failureReason}` : ""}`
      : `${order.recipientName}, ${order.deliveryCity}`;
  return {
    key: `${order.id}:${order.status}`,
    message: `${prefix}: ${order.trackingNumber} (${detail})`,
  };
}

interface AlertItem {
  key: string;
  message: string;
}

interface MerchantNotificationsContextValue {
  messages: string[];
  unread: number;
  syncOrders: (orders: MerchantOrder[]) => void;
  markRead: () => void;
}

const MerchantNotificationsContext = createContext<MerchantNotificationsContextValue>({
  messages: [],
  unread: 0,
  syncOrders: () => {},
  markRead: () => {},
});

export const useMerchantNotifications = () => useContext(MerchantNotificationsContext);

function readSeenKeys(): Set<string> {
  if (typeof window === "undefined") return new Set();
  try {
    const raw = localStorage.getItem(SEEN_STORAGE_KEY);
    if (!raw) return new Set();
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? new Set(parsed.map(String)) : new Set();
  } catch {
    return new Set();
  }
}

function writeSeenKeys(keys: Set<string>): void {
  if (typeof window === "undefined") return;
  try {
    localStorage.setItem(SEEN_STORAGE_KEY, JSON.stringify(Array.from(keys).slice(-200)));
  } catch {
    // ignore localStorage quota errors
  }
}

export function MerchantNotificationsProvider({ children }: { children: ReactNode }) {
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [unread, setUnread] = useState(0);

  const syncOrders = useCallback((orders: MerchantOrder[]) => {
    const nextAlerts = orders
      .map(formatOrderAlert)
      .filter((item): item is AlertItem => item !== null);

    const seen = readSeenKeys();
    const unreadCount = nextAlerts.filter((item) => !seen.has(item.key)).length;
    setAlerts(nextAlerts);
    setUnread(unreadCount);
  }, []);

  const markRead = useCallback(() => {
    if (alerts.length === 0) {
      setUnread(0);
      return;
    }
    const seen = readSeenKeys();
    for (const item of alerts) {
      seen.add(item.key);
    }
    writeSeenKeys(seen);
    setUnread(0);
  }, [alerts]);

  useEffect(() => {
    const handleStorage = (event: StorageEvent) => {
      if (event.key === SEEN_STORAGE_KEY) {
        const seen = readSeenKeys();
        setUnread(alerts.filter((item) => !seen.has(item.key)).length);
      }
    };
    window.addEventListener("storage", handleStorage);
    return () => window.removeEventListener("storage", handleStorage);
  }, [alerts]);

  const messages = alerts.map((item) => item.message);

  return (
    <MerchantNotificationsContext.Provider value={{ messages, unread, syncOrders, markRead }}>
      {children}
    </MerchantNotificationsContext.Provider>
  );
}

export function MerchantBell() {
  const { messages, unread, markRead } = useMerchantNotifications();
  return (
    <NotificationsPopover
      unreadCount={unread}
      messages={messages.length > 0 ? messages : ["No new notifications"]}
      onRead={markRead}
    />
  );
}
