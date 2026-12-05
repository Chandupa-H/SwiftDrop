"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  MapPin,
  Navigation,
  Radio,
  RefreshCw,
  Search,
  Truck,
  Wifi,
  WifiOff,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { getLiveTrackingDeliveries } from "../api/dispatcher.api";
import type {
  DispatcherLiveTrackingItemDTO,
  LiveTrackingCourierLocationDTO,
} from "../api/dispatcher.dto";

const LiveTrackingMap = dynamic(
  () => import("./LiveTrackingMap").then((mod) => mod.LiveTrackingMap),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-[500px] w-full items-center justify-center rounded-xl border border-[#e5eee8] bg-muted/20 text-sm text-muted-foreground">
        Loading live tracking map...
      </div>
    ),
  }
);

const STATUS_FILTERS = [
  { key: "all", label: "All Active" },
  { key: "pending", label: "Pending" },
  { key: "picked_up", label: "Picked Up" },
  { key: "in_transit", label: "In Transit" },
  { key: "out_for_delivery", label: "Out for Delivery" },
] as const;

function buildLiveTrackingWsUrl(courierId: number): string {
  const apiUrl = new URL(
    process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000/api/v1",
    window.location.href
  );
  apiUrl.protocol = apiUrl.protocol === "https:" ? "wss:" : "ws:";
  apiUrl.pathname = `${apiUrl.pathname.replace(/\/$/, "")}/dispatch/ws/live-tracking/${courierId}`;
  return apiUrl.toString();
}

function formatStatusLabel(status: string): string {
  return status.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function LiveTrackingView() {
  const [items, setItems] = useState<DispatcherLiveTrackingItemDTO[]>([]);
  const [liveGpsCount, setLiveGpsCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [selectedParcelId, setSelectedParcelId] = useState<number | null>(null);
  const [wsStatus, setWsStatus] = useState<
    "disconnected" | "connecting" | "connected"
  >("disconnected");

  const socketRef = useRef<WebSocket | null>(null);

  const fetchDeliveries = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getLiveTrackingDeliveries({
        search: search.trim() || undefined,
        status: statusFilter !== "all" ? statusFilter : undefined,
      });
      setItems(data.items);
      setLiveGpsCount(data.live_gps_count);
      setSelectedParcelId((prev) => {
        if (prev && data.items.some((item) => item.parcel_id === prev)) {
          return prev;
        }
        return data.items[0]?.parcel_id ?? null;
      });
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Failed to load live tracking deliveries."
      );
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter]);

  useEffect(() => {
    fetchDeliveries();
  }, [fetchDeliveries]);

  const selectedDelivery = useMemo(
    () => items.find((i) => i.parcel_id === selectedParcelId) ?? null,
    [items, selectedParcelId]
  );

  // Subscribe to selected courier's live GPS WebSocket stream
  useEffect(() => {
    const courierId = selectedDelivery?.courier_id;
    if (!courierId) {
      setWsStatus("disconnected");
      return;
    }

    let cancelled = false;
    setWsStatus("connecting");
    const ws = new WebSocket(buildLiveTrackingWsUrl(courierId));
    socketRef.current = ws;

    const pingInterval = window.setInterval(() => {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send("ping");
      }
    }, 25000);

    ws.onopen = () => {
      if (!cancelled) setWsStatus("connected");
    };

    ws.onmessage = (event) => {
      if (cancelled || event.data === "pong") return;
      try {
        const msg = JSON.parse(event.data) as {
          type?: string;
          data?: LiveTrackingCourierLocationDTO;
        };
        if (msg.type === "courier.location.updated" && msg.data) {
          const updated = msg.data;
          setItems((prev) =>
            prev.map((item) =>
              item.courier_id === updated.courier_id
                ? { ...item, courier_location: updated }
                : item
            )
          );
        }
      } catch {
        // Ignore non-JSON frames
      }
    };

    ws.onerror = () => {
      if (!cancelled) setWsStatus("disconnected");
    };

    ws.onclose = () => {
      if (!cancelled) setWsStatus("disconnected");
    };

    return () => {
      cancelled = true;
      window.clearInterval(pingInterval);
      ws.close();
      socketRef.current = null;
    };
  }, [selectedDelivery?.courier_id]);

  return (
    <div className="space-y-4">
      {/* Top Controls & Telemetry Status */}
      <Card className="p-4">
        <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
          <div className="flex flex-1 items-center gap-2">
            <div className="relative flex-1 max-w-sm">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search tracking #, courier, city..."
                className="w-full rounded-lg border border-[#e5eee8] bg-background py-2 pl-9 pr-3 text-sm outline-none focus:ring-2 focus:ring-emerald-500/40"
              />
            </div>

            <Button
              variant="secondary"
              size="sm"
              onClick={fetchDeliveries}
              disabled={loading}
            >
              <RefreshCw
                className={`mr-1.5 h-4 w-4 ${loading ? "animate-spin" : ""}`}
              />
              Refresh
            </Button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="outline" className="gap-1.5 px-2.5 py-1">
              <Radio className="h-3.5 w-3.5 text-emerald-600" />
              {liveGpsCount} / {items.length} Live GPS
            </Badge>

            <Badge
              variant={wsStatus === "connected" ? "default" : "outline"}
              className="gap-1.5 px-2.5 py-1"
            >
              {wsStatus === "connected" ? (
                <Wifi className="h-3.5 w-3.5" />
              ) : (
                <WifiOff className="h-3.5 w-3.5" />
              )}
              {wsStatus === "connected"
                ? "WebSocket Live"
                : wsStatus === "connecting"
                ? "Connecting..."
                : "Standby"}
            </Badge>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap gap-1.5">
          {STATUS_FILTERS.map((filter) => (
            <button
              key={filter.key}
              type="button"
              onClick={() => setStatusFilter(filter.key)}
              className={`rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                statusFilter === filter.key
                  ? "bg-emerald-700 text-white"
                  : "bg-muted text-muted-foreground hover:bg-muted/80"
              }`}
            >
              {filter.label}
            </button>
          ))}
        </div>
      </Card>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {/* Main Split View: Active Deliveries Sidebar + Interactive Map */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left: Active Deliveries List */}
        <Card className="lg:col-span-4 flex flex-col overflow-hidden">
          <div className="border-b border-[#e5eee8] px-4 py-3">
            <h2 className="text-sm font-semibold">
              Assigned Deliveries ({items.length})
            </h2>
            <p className="text-xs text-muted-foreground">
              Select a delivery to follow the courier&apos;s live GPS route.
            </p>
          </div>

          <div className="max-h-[460px] divide-y divide-[#e5eee8] overflow-y-auto">
            {loading && items.length === 0 ? (
              <div className="p-6 text-center text-sm text-muted-foreground">
                Loading active deliveries...
              </div>
            ) : items.length === 0 ? (
              <div className="p-6 text-center text-sm text-muted-foreground">
                No active assigned deliveries found.
              </div>
            ) : (
              items.map((item) => {
                const isSelected = item.parcel_id === selectedParcelId;
                const hasGps = Boolean(item.courier_location);
                return (
                  <button
                    key={item.parcel_id}
                    type="button"
                    onClick={() => setSelectedParcelId(item.parcel_id)}
                    className={`w-full px-4 py-3 text-left transition-colors ${
                      isSelected
                        ? "bg-emerald-50/70 dark:bg-emerald-950/30"
                        : "hover:bg-muted/40"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs font-semibold text-emerald-800 dark:text-emerald-300">
                        {item.tracking_number}
                      </span>
                      <Badge variant="outline" className="text-[10px]">
                        {formatStatusLabel(item.status)}
                      </Badge>
                    </div>

                    <div className="mt-1.5 flex items-center gap-1.5 text-xs text-foreground">
                      <Truck className="h-3.5 w-3.5 text-muted-foreground" />
                      <span className="font-medium">
                        {item.courier_name ?? "Unassigned"}
                      </span>
                      {item.vehicle_type && (
                        <span className="text-muted-foreground">
                          ({item.vehicle_type})
                        </span>
                      )}
                    </div>

                    <div className="mt-1 flex items-center justify-between text-xs text-muted-foreground">
                      <span className="truncate">
                        {item.delivery_city} — {item.recipient_name}
                      </span>
                      <span
                        className={`ml-2 shrink-0 font-medium ${
                          hasGps ? "text-emerald-600" : "text-amber-600"
                        }`}
                      >
                        {hasGps ? "● GPS Live" : "○ No GPS"}
                      </span>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </Card>

        {/* Right: Live Map + Selected Delivery Telemetry */}
        <div className="lg:col-span-8 space-y-4">
          <LiveTrackingMap
            selected={selectedDelivery}
            allItems={items}
            onSelectDelivery={setSelectedParcelId}
          />

          {selectedDelivery && (
            <Card className="p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <Navigation className="h-4 w-4 text-emerald-600" />
                    <h3 className="text-sm font-semibold">
                      {selectedDelivery.tracking_number} —{" "}
                      {selectedDelivery.courier_name}
                    </h3>
                  </div>
                  <p className="mt-1 text-xs text-muted-foreground">
                    Recipient: {selectedDelivery.recipient_name} (
                    {selectedDelivery.recipient_phone})
                  </p>
                </div>

                <div className="text-right text-xs">
                  {selectedDelivery.courier_location ? (
                    <>
                      <p className="font-mono font-medium text-emerald-700 dark:text-emerald-400">
                        {selectedDelivery.courier_location.lat.toFixed(5)},{" "}
                        {selectedDelivery.courier_location.lng.toFixed(5)}
                      </p>
                      <p className="text-muted-foreground">
                        Last GPS ping:{" "}
                        {selectedDelivery.courier_location.updated_at
                          ? new Date(
                              selectedDelivery.courier_location.updated_at
                            ).toLocaleTimeString()
                          : "Live"}
                      </p>
                    </>
                  ) : (
                    <p className="text-amber-600">
                      Waiting for courier to enable GPS tracking...
                    </p>
                  )}
                </div>
              </div>

              <div className="mt-3 grid grid-cols-1 gap-2 border-t border-[#e5eee8] pt-3 text-xs sm:grid-cols-2">
                <div className="flex items-start gap-2">
                  <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                  <div>
                    <span className="font-medium text-foreground">Pickup:</span>{" "}
                    <span className="text-muted-foreground">
                      {selectedDelivery.pickup_address || "Sender Address"}
                    </span>
                  </div>
                </div>
                <div className="flex items-start gap-2">
                  <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                  <div>
                    <span className="font-medium text-foreground">
                      Drop-off:
                    </span>{" "}
                    <span className="text-muted-foreground">
                      {selectedDelivery.dropoff_address},{" "}
                      {selectedDelivery.delivery_city}
                    </span>
                  </div>
                </div>
              </div>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
