"use client";

import { Suspense, useState } from "react";
import { DashboardSidebar } from "./dashboard-sidebar";
import { DashboardTopbar } from "./dashboard-topbar";
import { MobileNav } from "./mobile-nav";
import { MobileTabBar } from "./mobile-tab-bar";
import { PageContainer } from "./page-container";
import type { DashboardRoleConfig } from "@/lib/dashboard/types";
import "./dashboard-theme.css";

export function DashboardShell({
  config,
  userSlot,
  notificationSlot,
  unreadNotifications = 0,
  children,
}: {
  config: DashboardRoleConfig;
  userSlot: React.ReactNode;
  notificationSlot?: React.ReactNode;
  unreadNotifications?: number;
  children: React.ReactNode;
}) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  return (
    <div className="dashboard-theme dashboard-shell-grid">
      <a
        href="#main-content"
        className="dashboard-skip-link"
      >
        Skip to content
      </a>

      <Suspense fallback={null}>
        <DashboardSidebar config={config} />
        <MobileNav
          config={config}
          open={mobileMenuOpen}
          onClose={() => setMobileMenuOpen(false)}
        />
      </Suspense>

      <div className="dashboard-main-column">
        <Suspense fallback={null}>
          <DashboardTopbar
            config={config}
            userSlot={userSlot}
            notificationSlot={notificationSlot}
            unreadNotifications={unreadNotifications}
            mobileMenuOpen={mobileMenuOpen}
            onMenuOpen={() => setMobileMenuOpen(true)}
          />
        </Suspense>
        <main id="main-content" className="dashboard-page-scroll">
          <PageContainer>{children}</PageContainer>
        </main>
        <Suspense fallback={null}>
          <MobileTabBar config={config} />
        </Suspense>
      </div>
    </div>
  );
}
