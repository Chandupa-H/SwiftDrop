import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ParcelsTable } from "./ParcelsTable";
import type { ParcelListItem } from "../types";

const parcels: ParcelListItem[] = Array.from({ length: 6 }, (_, index) => ({
  trackingId: `NXD-${index + 1}`,
  customerName: `Customer ${index + 1}`,
  destination: "Colombo",
  status: "pending",
  assignedAt: "2026-11-10T08:00:00+05:30",
  assignedAtDisplay: "08:00 AM",
  eta: null,
}));

describe("ParcelsTable pagination", () => {
  it("opens the selected parcel from the row or tracking ID", () => {
    const onOpen = vi.fn();
    render(
      <ParcelsTable parcels={parcels} total={6} page={1} pageSize={6} filter="all"
        onFilterChange={vi.fn()} onPageChange={vi.fn()} onOpen={onOpen} />
    );
    const table = within(screen.getByRole("table"));
    expect(table.getAllByRole("columnheader")).toHaveLength(5);
    expect(table.queryByRole("combobox")).toBeNull();
    fireEvent.click(table.getByText("Customer 2"));
    fireEvent.click(table.getByRole("button", { name: "Open parcel NXD-3" }));
    expect(onOpen.mock.calls).toEqual([["NXD-2"], ["NXD-3"]]);
  });

  it("shows the current range and requests the next page", () => {
    const onPageChange = vi.fn();

    render(
      <ParcelsTable
        parcels={parcels}
        total={25}
        page={1}
        pageSize={6}
        filter="all"
        onFilterChange={vi.fn()}
        onPageChange={onPageChange}
        onOpen={vi.fn()}
      />
    );

    expect(screen.getByText("Showing 1–6 of 25")).toBeInTheDocument();
    expect(screen.getByText("Page 1 of 5")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous parcel page" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Next parcel page" }));
    expect(onPageChange).toHaveBeenCalledWith(2);
  });
});
