import { beforeEach, describe, expect, it, vi } from "vitest";
import { fetchCustomerParcelsAction, cancelCustomerParcelAction } from "./parcels";
import { getCustomerParcels, cancelCustomerParcel } from "../api/customer.api";
import { getCustomerAuthHeaders } from "../api/customer.server";

vi.mock("../api/customer.api", () => ({ getCustomerParcels: vi.fn(), cancelCustomerParcel: vi.fn() }));
vi.mock("../api/customer.server", () => ({ getCustomerAuthHeaders: vi.fn(async () => undefined) }));

describe("fetchCustomerParcelsAction", () => {
  beforeEach(() => vi.clearAllMocks());
  it("retains dashboard defaults", async () => {
    await fetchCustomerParcelsAction("all");
    expect(getCustomerParcels).toHaveBeenCalledWith({ status: undefined, limit: 10, offset: 0 }, true);
  });
  it("maps active filters and page numbers to API pagination", async () => {
    await fetchCustomerParcelsAction("active", 3, false);
    expect(getCustomerParcels).toHaveBeenCalledWith({ status: "picked_up,in_transit,out_for_delivery", limit: 10, offset: 20 }, false);
  });
  it("normalizes invalid page numbers", async () => {
    await fetchCustomerParcelsAction("pending", -1);
    expect(getCustomerParcels).toHaveBeenCalledWith({ status: "pending", limit: 10, offset: 0 }, true);
  });
  it.each([
    ["pending", "pending"],
    ["delivered", "delivered"],
    ["cancelled", "cancelled"],
  ] as const)("maps the %s filter without changing pagination totals", async (filter, status) => {
    const page = { items: [], total: 17 };
    vi.mocked(getCustomerParcels).mockResolvedValueOnce(page);
    await expect(fetchCustomerParcelsAction(filter, 2, false)).resolves.toBe(page);
    expect(getCustomerParcels).toHaveBeenCalledWith({ status, limit: 10, offset: 10 }, false);
  });
  it("forwards customer Authorization headers from the server session when authenticated", async () => {
    vi.mocked(getCustomerAuthHeaders).mockResolvedValueOnce({ Authorization: "Bearer luka-token" });
    await fetchCustomerParcelsAction("all", 1, false);
    expect(getCustomerParcels).toHaveBeenCalledWith(
      { status: undefined, limit: 10, offset: 0 },
      false,
      { headers: { Authorization: "Bearer luka-token" }, cache: "no-store" }
    );

    vi.mocked(getCustomerAuthHeaders).mockResolvedValueOnce({ Authorization: "Bearer amara-token" });
    await cancelCustomerParcelAction("NXD-CUS-999", "Changed plans", false);
    expect(cancelCustomerParcel).toHaveBeenCalledWith(
      "NXD-CUS-999",
      { reason: "Changed plans" },
      false,
      { headers: { Authorization: "Bearer amara-token" }, cache: "no-store" }
    );
  });
});
