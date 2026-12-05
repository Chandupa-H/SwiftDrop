import { getCustomerProfile, getCustomerAuthHeaders } from "../api/customer.server";
import {
  getCustomerDashboardSummary,
  getCustomerParcels,
} from "../api/customer.api";
import { getMockDashboardSummary } from "../api/customer.mock";
import {
  mapCustomerProfile,
  mapCustomerDashboardSummary,
  mapCustomerParcelListItem,
} from "../api/customer.mappers";
import { CustomerDashboardView } from "./DashboardView";

/**
 * Async server component that fetches customer dashboard data.
 * Wrapped in Suspense by the page with loading.tsx fallback.
 */
export async function CustomerDashboardData() {
  const authHeaders = await getCustomerAuthHeaders();
  const requestOptions: RequestInit | undefined = authHeaders
    ? { headers: authHeaders, cache: "no-store" }
    : undefined;

  const [profileDto, summaryDto, parcelsDto] = await Promise.all([
    getCustomerProfile(),
    requestOptions
      ? getCustomerDashboardSummary(requestOptions)
      : Promise.resolve(getMockDashboardSummary()),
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
