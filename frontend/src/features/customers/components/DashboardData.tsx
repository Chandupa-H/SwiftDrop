import { connection } from "next/server";
import { getCustomerProfile, getCustomerAuthHeaders } from "../api/customer.server";
import {
  getCustomerDashboardSummary,
  getCustomerParcels,
} from "../api/customer.api";
import type { CustomerDashboardSummaryDTO } from "../api/customer.dto";
import {
  mapCustomerProfile,
  mapCustomerDashboardSummary,
  mapCustomerParcelListItem,
} from "../api/customer.mappers";
import { CustomerDashboardView } from "./DashboardView";

const EMPTY_DASHBOARD_SUMMARY: CustomerDashboardSummaryDTO = {
  totals: {
    total_orders: 0,
    active_deliveries: 0,
    delivered: 0,
    pending: 0,
    cancelled: 0,
  },
  kpis: [
    { key: "active_deliveries", value: 0, delta_pct: 0 },
    { key: "delivered", value: 0, delta_pct: 0 },
    { key: "pending", value: 0, delta_pct: 0 },
    { key: "total_orders", value: 0, delta_pct: 0 },
  ],
  weekly_orders: [],
};

/**
 * Async server component that fetches customer dashboard data.
 * Wrapped in Suspense by the page with loading.tsx fallback.
 */
export async function CustomerDashboardData() {
  await connection();

  const authHeaders = await getCustomerAuthHeaders();
  const requestOptions: RequestInit | undefined = authHeaders
    ? { headers: authHeaders, cache: "no-store" }
    : undefined;

  const [profileDto, summaryDto, parcelsDto] = await Promise.all([
    getCustomerProfile(),
    requestOptions
      ? getCustomerDashboardSummary(requestOptions)
      : Promise.resolve(EMPTY_DASHBOARD_SUMMARY),
    requestOptions
      ? getCustomerParcels({ limit: 10 }, true, requestOptions)
      : Promise.resolve({ items: [], total: 0 }),
  ]);

  const profile = mapCustomerProfile(profileDto);
  const summary = mapCustomerDashboardSummary(summaryDto, "");
  const parcels = parcelsDto.items.map(mapCustomerParcelListItem);

  return (
    <CustomerDashboardView
      greeting="Welcome,"
      userName={profile.fullName}
      summary={summary}
      parcels={parcels}
      parcelsTotal={parcelsDto.total}
      userProfile={profile}
    />
  );
}
