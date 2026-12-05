"use client";

import "leaflet/dist/leaflet.css";

import * as L from "leaflet";
import { useEffect, useMemo, useState } from "react";
import {
  MapContainer,
  Marker,
  Polyline,
  TileLayer,
  Tooltip,
  useMap,
} from "react-leaflet";
import {
  getShortestDrivingRoute,
  type RoutingPoint,
} from "@/features/couriers/api/routing.service";
import type { DispatcherLiveTrackingItemDTO } from "../api/dispatcher.dto";

const DEFAULT_CENTER: L.LatLngTuple = [6.9271, 79.8612]; // Colombo, Sri Lanka

function markerIcon(label: string, color: string): L.DivIcon {
  return L.divIcon({
    className: "",
    html: `<span style="display:grid;place-items:center;width:32px;height:32px;border:2px solid white;border-radius:50%;background:${color};color:white;font:bold 11px sans-serif;box-shadow:0 2px 6px rgba(0,0,0,0.35)">${label}</span>`,
    iconSize: [32, 32],
    iconAnchor: [16, 16],
  });
}

function MapViewportSync({ points }: { points: RoutingPoint[] }) {
  const map = useMap();

  useEffect(() => {
    if (points.length === 0) return;
    if (points.length === 1) {
      map.setView([points[0].lat, points[0].lng], 14);
      return;
    }
    const bounds: L.LatLngTuple[] = points.map((p) => [p.lat, p.lng]);
    map.fitBounds(bounds, { padding: [36, 36], maxZoom: 15 });
  }, [map, points]);

  return null;
}

interface LiveTrackingMapProps {
  selected: DispatcherLiveTrackingItemDTO | null;
  allItems: DispatcherLiveTrackingItemDTO[];
  onSelectDelivery?: (parcelId: number) => void;
}

export function LiveTrackingMap({
  selected,
  allItems,
  onSelectDelivery,
}: LiveTrackingMapProps) {
  const [mapInstanceKey, setMapInstanceKey] = useState<string | null>(null);
  const [routePoints, setRoutePoints] = useState<RoutingPoint[]>([]);
  const [routeInfo, setRouteInfo] = useState<{
    distanceKm: string;
    durationMin: number;
  } | null>(null);

  // Ensure a fresh DOM container on every mount/navigation (prevents React 19 / Next.js
  // route-cache reuse of a DOM node that still has Leaflet's internal _leaflet_id)
  useEffect(() => {
    setMapInstanceKey(`dispatcher-map-${Date.now()}-${Math.random().toString(36).slice(2)}`);
    return () => {
      setMapInstanceKey(null);
    };
  }, []);

  const courierLat = selected?.courier_location?.lat;
  const courierLng = selected?.courier_location?.lng;
  const courierPoint = useMemo<RoutingPoint | null>(() => {
    if (courierLat === undefined || courierLng === undefined) return null;
    return { lat: courierLat, lng: courierLng };
  }, [courierLat, courierLng]);

  const targetDestination = useMemo<RoutingPoint | null>(() => {
    if (!selected) return null;
    if (selected.status === "pending" && selected.pickup) {
      return selected.pickup;
    }
    return selected.dropoff ?? selected.pickup ?? null;
  }, [selected]);

  // Compute live OSRM driving route whenever courier moves or selected parcel changes
  useEffect(() => {
    if (!courierPoint || !targetDestination) {
      setRoutePoints([]);
      setRouteInfo(null);
      return;
    }

    const controller = new AbortController();
    getShortestDrivingRoute(courierPoint, targetDestination, controller.signal)
      .then((res) => {
        setRoutePoints(res.points);
        setRouteInfo({
          distanceKm: (res.distanceMeters / 1000).toFixed(1),
          durationMin: Math.max(1, Math.round(res.durationSeconds / 60)),
        });
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setRoutePoints([]);
          setRouteInfo(null);
        }
      });

    return () => controller.abort();
  }, [courierPoint, targetDestination]);

  const viewportPoints = useMemo<RoutingPoint[]>(() => {
    const pts: RoutingPoint[] = [];
    if (selected) {
      if (courierPoint) pts.push(courierPoint);
      if (selected.pickup) pts.push(selected.pickup);
      if (selected.dropoff) pts.push(selected.dropoff);
    } else {
      for (const item of allItems) {
        if (item.courier_location) {
          pts.push({
            lat: item.courier_location.lat,
            lng: item.courier_location.lng,
          });
        }
      }
    }
    return pts;
  }, [selected, courierPoint, allItems]);

  const courierIcon = useMemo(() => markerIcon("C", "#2563eb"), []);
  const pickupIcon = useMemo(() => markerIcon("P", "#d97706"), []);
  const dropoffIcon = useMemo(() => markerIcon("D", "#059669"), []);

  return (
    <div className="relative h-[500px] w-full overflow-hidden rounded-xl border border-[#e5eee8] bg-muted/20">
      {mapInstanceKey ? (
      <MapContainer
        key={mapInstanceKey}
        center={DEFAULT_CENTER}
        zoom={12}
        className="h-full w-full z-0"
      >
        <TileLayer
          attribution="&copy; OpenStreetMap contributors"
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />

        <MapViewportSync points={viewportPoints} />

        {selected ? (
          <>
            {courierPoint && (
              <Marker
                position={[courierPoint.lat, courierPoint.lng]}
                icon={courierIcon}
              >
                <Tooltip direction="top" offset={[0, -14]} permanent>
                  <span className="font-semibold">
                    {selected.courier_name ?? "Courier"} (Live)
                  </span>
                </Tooltip>
              </Marker>
            )}

            {selected.pickup && (
              <Marker
                position={[selected.pickup.lat, selected.pickup.lng]}
                icon={pickupIcon}
              >
                <Tooltip direction="top" offset={[0, -14]}>
                  Pickup: {selected.pickup_address || "Sender Location"}
                </Tooltip>
              </Marker>
            )}

            {selected.dropoff && (
              <Marker
                position={[selected.dropoff.lat, selected.dropoff.lng]}
                icon={dropoffIcon}
              >
                <Tooltip direction="top" offset={[0, -14]}>
                  Drop-off: {selected.dropoff_address}
                </Tooltip>
              </Marker>
            )}

            {routePoints.length > 1 && (
              <Polyline
                positions={routePoints.map((p) => [p.lat, p.lng])}
                pathOptions={{ color: "#2563eb", weight: 4, opacity: 0.85 }}
              />
            )}
          </>
        ) : (
          allItems.map((item) =>
            item.courier_location ? (
              <Marker
                key={item.parcel_id}
                position={[item.courier_location.lat, item.courier_location.lng]}
                icon={courierIcon}
                eventHandlers={{
                  click: () => onSelectDelivery?.(item.parcel_id),
                }}
              >
                <Tooltip direction="top" offset={[0, -14]}>
                  {item.courier_name} — {item.tracking_number}
                </Tooltip>
              </Marker>
            ) : null
          )
        )}
      </MapContainer>
      ) : (
        <div className="flex h-full w-full items-center justify-center text-sm text-muted-foreground">
          Initializing map...
        </div>
      )}

      {/* Floating Legend & Route Info */}
      <div className="pointer-events-none absolute bottom-3 left-3 z-[400] flex flex-wrap items-center gap-2">
        <div className="flex items-center gap-3 rounded-lg border border-[#e5eee8] bg-background/95 px-3 py-1.5 text-xs shadow-sm backdrop-blur">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-blue-600" />
            Courier
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-amber-600" />
            Pickup
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-600" />
            Drop-off
          </span>
        </div>

        {routeInfo && (
          <div className="rounded-lg border border-blue-200 bg-blue-50/95 px-3 py-1.5 text-xs font-medium text-blue-900 shadow-sm">
            ETA ~{routeInfo.durationMin} min ({routeInfo.distanceKm} km)
          </div>
        )}
      </div>
    </div>
  );
}
