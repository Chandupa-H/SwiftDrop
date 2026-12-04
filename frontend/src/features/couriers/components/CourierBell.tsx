"use client";

import { useCourierMessages } from "./CourierUpdates";
import { NotificationsPopover } from "@/components/dashboard/shell/dashboard-topbar";

export function CourierBell() {
  const { messages, unread, markRead } = useCourierMessages();
  return <NotificationsPopover unreadCount={unread} messages={messages} onRead={markRead} />;
}

