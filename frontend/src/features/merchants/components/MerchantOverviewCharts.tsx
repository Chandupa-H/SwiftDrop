"use client";

import { useMemo, useState } from "react";
import { BarChart3, MapPin, PieChart } from "lucide-react";
import { DonutChart, type BarChartItem, BarChart } from "@/components/dashboard";
import type { DonutSegment } from "@/lib/dashboard/types";
import type { MerchantOrder } from "../types";

interface MerchantOverviewChartsProps {
  orders: MerchantOrder[];
}

function parseOrderDate(raw: string): Date | null {
  if (!raw) return null;
  const normalized = raw.includes("T") ? raw : raw.replace(" ", "T");
  const parsed = new Date(normalized);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

function toLocalDayKey(date: Date): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function MerchantOverviewCharts({ orders }: MerchantOverviewChartsProps) {
  const [hoveredCity, setHoveredCity] = useState<string | null>(null);

  // 1. Live Delivery Status Breakdown (DonutChart using dashboard-theme tokens)
  const statusSegments: DonutSegment[] = useMemo(() => {
    let awaiting = 0;
    let inProgress = 0;
    let delivered = 0;
    let issues = 0;

    for (const order of orders) {
      if (order.status === "delivered") {
        delivered += 1;
      } else if (order.status === "failed" || order.status === "cancelled") {
        issues += 1;
      } else if (order.status === "in_transit" || order.status === "out_for_delivery") {
        inProgress += 1;
      } else {
        awaiting += 1;
      }
    }

    return [
      { key: "delivered", label: "Delivered", value: delivered, tone: "success" },
      { key: "in_progress", label: "In Progress", value: inProgress, tone: "info" },
      { key: "awaiting", label: "Created / Picked Up", value: awaiting, tone: "warning" },
      { key: "issues", label: "Issues / Failed", value: issues, tone: "danger" },
    ];
  }, [orders]);

  // 2. Live Last 7 Days Shipment Volume (BarChart using dashboard-theme tokens)
  const { weeklyItems, weeklyMax, weeklyTotal } = useMemo(() => {
    const countsByDay = new Map<string, number>();
    for (const order of orders) {
      const dt = parseOrderDate(order.createdAt);
      if (!dt) continue;
      const key = toLocalDayKey(dt);
      countsByDay.set(key, (countsByDay.get(key) ?? 0) + 1);
    }

    const items: BarChartItem[] = [];
    const now = new Date();
    let total = 0;
    let maxVal = 0;

    for (let offset = 6; offset >= 0; offset -= 1) {
      const day = new Date(now);
      day.setDate(now.getDate() - offset);
      const key = toLocalDayKey(day);
      const count = countsByDay.get(key) ?? 0;
      const isToday = offset === 0;
      const label = isToday
        ? "Today"
        : day.toLocaleDateString("en-US", { weekday: "short" });
      const dayFull = day.toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
      });

      total += count;
      if (count > maxVal) maxVal = count;

      items.push({
        key,
        label,
        value: count,
        highlight: isToday,
        ariaLabel: `${dayFull}: ${count} shipment${count === 1 ? "" : "s"}`,
      });
    }

    return {
      weeklyItems: items,
      weeklyMax: Math.max(maxVal, 5),
      weeklyTotal: total,
    };
  }, [orders]);

  // 3. Live Top Destinations & Payment Mix (Real orders breakdown)
  const { topCities, codCount, prepaidCount, codTotal } = useMemo(() => {
    const cityMap = new Map<string, number>();
    let cod = 0;
    let prepaid = 0;
    let codSum = 0;

    for (const order of orders) {
      const city = (order.deliveryCity || "Other").trim();
      cityMap.set(city, (cityMap.get(city) ?? 0) + 1);
      if (!order.isPrepaid && order.codAmount > 0) {
        cod += 1;
        codSum += order.codAmount;
      } else {
        prepaid += 1;
      }
    }

    const sortedCities = Array.from(cityMap.entries())
      .sort((a, b) => b[1] - a[1])
      .slice(0, 4)
      .map(([city, count]) => ({
        city,
        count,
        pct: orders.length > 0 ? Math.round((count / orders.length) * 100) : 0,
      }));

    return {
      topCities: sortedCities,
      codCount: cod,
      prepaidCount: prepaid,
      codTotal: codSum,
    };
  }, [orders]);

  const codPct = orders.length > 0 ? Math.round((codCount / orders.length) * 100) : 0;
  const prepaidPct = orders.length > 0 ? 100 - codPct : 0;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
      {/* Chart 1: Delivery Status Breakdown */}
      <div className="bg-white border border-[#E5E7EB] rounded-xl p-5 shadow-sm flex flex-col justify-between">
        <div className="flex items-start justify-between gap-2 mb-3">
          <div>
            <h3 className="text-sm font-bold text-[#064E3B]">Delivery Status Mix</h3>
            <p className="text-[11px] text-gray-500 mt-0.5">
              Live parcel breakdown across all stages
            </p>
          </div>
          <span className="h-7 w-7 rounded-lg bg-[#e3f6e8] text-[#12703a] flex items-center justify-center shrink-0">
            <PieChart className="w-4 h-4" />
          </span>
        </div>

        <DonutChart
          segments={statusSegments}
          total={orders.length}
          centerLabel="Parcels"
          compact
        />
      </div>

      {/* Chart 2: Last 7 Days Shipment Volume */}
      <div className="bg-white border border-[#E5E7EB] rounded-xl p-5 shadow-sm flex flex-col justify-between">
        <div className="flex items-start justify-between gap-2 mb-3">
          <div>
            <h3 className="text-sm font-bold text-[#064E3B]">7-Day Dispatch Trend</h3>
            <p className="text-[11px] text-gray-500 mt-0.5">
              {weeklyTotal} parcel{weeklyTotal === 1 ? "" : "s"} created in the last 7 days
            </p>
          </div>
          <span className="h-7 w-7 rounded-lg bg-[#e3f6e8] text-[#12703a] flex items-center justify-center shrink-0">
            <BarChart3 className="w-4 h-4" />
          </span>
        </div>

        <div className="flex-1 min-h-0">
          <BarChart items={weeklyItems} yMax={weeklyMax} yTicks={4} />
        </div>
      </div>

      {/* Chart 3: Top Cities & Payment Split */}
      <div className="bg-white border border-[#E5E7EB] rounded-xl p-5 shadow-sm flex flex-col justify-between gap-4">
        <div className="flex items-start justify-between gap-2">
          <div>
            <h3 className="text-sm font-bold text-[#064E3B]">Destinations & Payment Mix</h3>
            <p className="text-[11px] text-gray-500 mt-0.5">
              Top shipping hubs and COD vs. Prepaid share
            </p>
          </div>
          <span className="h-7 w-7 rounded-lg bg-[#e4eeff] text-[#1d4ed8] flex items-center justify-center shrink-0">
            <MapPin className="w-4 h-4" />
          </span>
        </div>

        {/* Top Destination Cities Horizontal Bars */}
        <div className="space-y-2.5 flex-1">
          {topCities.length === 0 ? (
            <div className="h-32 flex items-center justify-center rounded-lg bg-[#F8FAF8] border border-dashed border-[#E5E7EB] text-xs text-gray-500 text-center px-4">
              Create your first shipment to see destination insights.
            </div>
          ) : (
            topCities.map((item) => {
              const isHovered = hoveredCity === item.city;
              return (
                <div
                  key={item.city}
                  onMouseEnter={() => setHoveredCity(item.city)}
                  onMouseLeave={() => setHoveredCity(null)}
                  className="space-y-1 cursor-default"
                >
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-gray-800 truncate pr-2">
                      {item.city}
                    </span>
                    <span className="tabular-nums text-gray-600 font-semibold shrink-0">
                      {item.count} <span className="text-gray-400 font-normal">({item.pct}%)</span>
                    </span>
                  </div>
                  <div className="w-full h-2.5 rounded-full bg-[var(--dashboard-chart-track,#e5eee8)] overflow-hidden">
                    <div
                      className="h-full rounded-full transition-all duration-300"
                      style={{
                        width: `${Math.max(item.pct, 6)}%`,
                        background: isHovered
                          ? "linear-gradient(to right, var(--dashboard-chart-success, #16a34a), var(--dashboard-lime-from, #b6f36b))"
                          : "linear-gradient(to right, var(--dashboard-chart-success, #16a34a), var(--dashboard-chart-highlight, #6fd64a))",
                      }}
                    />
                  </div>
                </div>
              );
            })
          )}
        </div>

        {/* Real COD vs Prepaid Split Bar */}
        <div className="pt-3 border-t border-[#E5E7EB] space-y-2">
          <div className="flex items-center justify-between text-[11px]">
            <span className="font-semibold text-gray-700">Payment Method Split</span>
            <span className="text-[#064E3B] font-bold tabular-nums">
              COD: LKR {codTotal.toLocaleString()}
            </span>
          </div>
          <div className="w-full h-2.5 rounded-full bg-[var(--dashboard-chart-track,#e5eee8)] overflow-hidden flex">
            {orders.length > 0 && codPct > 0 && (
              <div
                className="h-full transition-all duration-300"
                style={{
                  width: `${codPct}%`,
                  backgroundColor: "var(--dashboard-chart-warning, #f59e0b)",
                }}
                title={`COD: ${codCount} order(s) (${codPct}%)`}
              />
            )}
            {orders.length > 0 && prepaidPct > 0 && (
              <div
                className="h-full transition-all duration-300"
                style={{
                  width: `${prepaidPct}%`,
                  backgroundColor: "var(--dashboard-chart-success, #16a34a)",
                }}
                title={`Prepaid: ${prepaidCount} order(s) (${prepaidPct}%)`}
              />
            )}
          </div>
          <div className="flex items-center justify-between text-[11px] text-gray-600 tabular-nums">
            <span className="inline-flex items-center gap-1.5">
              <span
                className="w-2.5 h-2.5 rounded-full"
                style={{ backgroundColor: "var(--dashboard-chart-warning, #f59e0b)" }}
              />
              COD: {codCount} ({codPct}%)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span
                className="w-2.5 h-2.5 rounded-full"
                style={{ backgroundColor: "var(--dashboard-chart-success, #16a34a)" }}
              />
              Prepaid: {prepaidCount} ({prepaidPct}%)
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
