import { render, screen } from "@testing-library/react";
import type { AnchorHTMLAttributes } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { courierDashboardConfig } from "@/features/couriers/config/dashboard.config";
import { customerDashboardConfig } from "@/features/customers/config/dashboard.config";
import { SidebarContent } from "./sidebar-content";

const { route } = vi.hoisted(() => ({
  route: { pathname: "/courier/dashboard", searchParams: new URLSearchParams() },
}));

vi.mock("next/navigation", () => ({
  usePathname: () => route.pathname,
  useSearchParams: () => route.searchParams,
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    ...props
  }: AnchorHTMLAttributes<HTMLAnchorElement> & { href: string }) => (
    <a href={href} {...props} />
  ),
}));

describe("SidebarContent", () => {
  beforeEach(() => {
    route.pathname = "/courier/dashboard";
    route.searchParams = new URLSearchParams();
  });

  it("renders the navigation and logout without a sidebar promo", () => {
    render(<SidebarContent config={courierDashboardConfig} />);

    expect(screen.getByText("SwiftDrop")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Log out" })).toBeInTheDocument();
    expect(screen.getByText("Overview")).toBeInTheDocument();
    expect(
      screen.getByText("Deliveries", { selector: ".dashboard-nav-section-label" })
    ).toBeInTheDocument();
    expect(screen.getByText("Activity")).toBeInTheDocument();
    expect(screen.getByText("Administration")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Dashboard" })).toHaveAttribute(
      "href",
      "/courier/dashboard"
    );
    expect(screen.getByRole("link", { name: "My Profile" })).toHaveAttribute(
      "href",
      "/courier/profile"
    );
    expect(screen.queryByText(/deliver smarter together/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Learn more")).not.toBeInTheDocument();
  });

  it("activates Delivery History on its list and detail routes", () => {
    route.pathname = "/courier/history/2001";
    render(<SidebarContent config={courierDashboardConfig} />);

    expect(
      screen.getByRole("link", { name: "Delivery History" })
    ).toHaveAttribute("aria-current", "page");
  });

  it("navigates to and activates Proof of Delivery", () => {
    route.pathname = "/courier/proof";
    render(<SidebarContent config={courierDashboardConfig} />);

    expect(screen.getByRole("link", { name: "Proof of Delivery" })).toHaveAttribute("href", "/courier/proof");
    expect(screen.getByRole("link", { name: "Proof of Delivery" })).toHaveAttribute("aria-current", "page");
  });

  it("navigates to and activates Failed Deliveries", () => {
    route.pathname = "/courier/failed";
    render(<SidebarContent config={courierDashboardConfig} />);

    expect(screen.getByRole("link", { name: "Failed Deliveries" })).toHaveAttribute("href", "/courier/failed");
    expect(screen.getByRole("link", { name: "Failed Deliveries" })).toHaveAttribute("aria-current", "page");
  });

  it("activates My Profile on the courier profile route", () => {
    route.pathname = "/courier/profile";
    render(<SidebarContent config={courierDashboardConfig} />);

    expect(screen.getByRole("link", { name: "My Profile" })).toHaveAttribute(
      "aria-current",
      "page"
    );
  });

  it("activates Track Parcel on receipt route when redirected from track parcel page (from=track)", () => {
    route.pathname = "/customer/history/receipt";
    route.searchParams = new URLSearchParams("from=track");
    render(<SidebarContent config={customerDashboardConfig} />);

    expect(screen.getByRole("link", { name: "Track Parcel" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Delivery History" })).not.toHaveAttribute("aria-current");
  });
});
