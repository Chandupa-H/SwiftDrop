"use client";

import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { useCourierNotifications } from "../hooks/useCourierNotifications";
import { invalidateCourierDeliveryRequests } from "../api/courier.api";

const CourierMessages = createContext<{ messages: string[]; unread: number; markRead: () => void }>({
  messages: [], unread: 0, markRead: () => {},
});

export const useCourierMessages = () => useContext(CourierMessages);

const CourierRevision = createContext(0);
export const useCourierRevision = () => useContext(CourierRevision);

export function CourierUpdates({ children }: { children: ReactNode }) {
  const [revision, setRevision] = useState(0);
  const [messages, setMessages] = useState<string[]>([]);
  const [unread, setUnread] = useState(0);
  const refresh = useCallback((message?: string) => {
    if (message) {
      setMessages(current => [message, ...current].slice(0, 20));
      setUnread(count => count + 1);
    }
    invalidateCourierDeliveryRequests();
    setRevision(value => value + 1);
  }, []);
  useCourierNotifications(refresh);
  return (
    <CourierMessages.Provider value={{ messages, unread, markRead: () => setUnread(0) }}>
      <CourierRevision.Provider value={revision}>{children}</CourierRevision.Provider>
    </CourierMessages.Provider>
  );
}
