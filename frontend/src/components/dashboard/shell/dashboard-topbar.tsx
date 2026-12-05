"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState, useTransition } from "react";
import { Bell, Menu, Search, ArrowLeft, Home, LogOut, Key, ChevronDown, Package, User } from "lucide-react";
import { getTopbarTitle } from "@/lib/dashboard/topbar";
import type { DashboardRoleConfig, DashboardUser } from "@/lib/dashboard/types";
import { logoutAction } from "@/lib/auth/logout";
import { ThemeToggle, ThemeToggleMenuItem } from "./theme-toggle";

export function DashboardTopbar({
  config,
  userSlot,
  unreadNotifications,
  notificationSlot,
  mobileMenuOpen,
  onMenuOpen,
}: {
  config: DashboardRoleConfig;
  userSlot: React.ReactNode;
  unreadNotifications: number;
  notificationSlot?: React.ReactNode;
  mobileMenuOpen: boolean;
  onMenuOpen: () => void;
}) {
  const searchRef = useRef<HTMLInputElement>(null);
  const [mobileSearchOpen, setMobileSearchOpen] = useState(false);
  const pathname = usePathname();
  const router = useRouter();
  const searchParams = typeof window !== "undefined" ? new URLSearchParams(window.location.search) : null;

  useEffect(() => {
    if (config.role !== "merchant" || typeof window === "undefined") return;
    const syncInputFromUrl = () => {
      const q = new URLSearchParams(window.location.search).get("q") || "";
      if (searchRef.current && searchRef.current.value !== q) {
        searchRef.current.value = q;
      }
    };
    syncInputFromUrl();
    window.addEventListener("popstate", syncInputFromUrl);
    return () => window.removeEventListener("popstate", syncInputFromUrl);
  }, [config.role, pathname]);

  useEffect(() => {
    if (mobileSearchOpen) searchRef.current?.focus();
  }, [mobileSearchOpen]);

  useEffect(() => {
    const handleEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape" && document.activeElement === searchRef.current) {
        searchRef.current?.blur();
        setMobileSearchOpen(false);
      }
    };

    window.addEventListener("keydown", handleEscape);
    return () => window.removeEventListener("keydown", handleEscape);
  }, []);

  return (
    <header className="dashboard-topbar" data-role={config.role}>
      <div className="dashboard-topbar-content">
        <div className="dashboard-topbar-leading">
          <button
            type="button"
            onClick={onMenuOpen}
            className="dashboard-menu-trigger"
            aria-label="Open menu"
            aria-expanded={mobileMenuOpen}
            aria-controls="dashboard-mobile-drawer"
          >
            <Menu aria-hidden="true" />
          </button>

          <div
            className="dashboard-page-title"
            aria-live={config.topbarTitle ? undefined : "polite"}
          >
            {getTopbarTitle(config, pathname, searchParams)}
          </div>
        </div>

        <div
          className={`dashboard-search ${
            mobileSearchOpen ? "is-expanded" : ""
          }`}
        >
          <Search className="dashboard-search-icon" aria-hidden="true" />
          <input
            ref={searchRef}
            type="search"
            placeholder={config.searchPlaceholder}
            aria-label="Search dashboard"
            onChange={(event) => {
              const term = event.target.value;
              if (config.role === "merchant") {
                const params = new URLSearchParams(window.location.search);
                params.set("tab", "orders");
                if (term.trim()) {
                  params.set("q", term.trim());
                } else {
                  params.delete("q");
                }
                router.replace(`/merchant/dashboard?${params.toString()}`, { scroll: false });
              }
            }}
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                event.currentTarget.blur();
                setMobileSearchOpen(false);
              } else if (event.key === "Enter") {
                const term = event.currentTarget.value.trim();
                if (config.role === "merchant") {
                  const params = new URLSearchParams(window.location.search);
                  params.set("tab", "orders");
                  if (term) {
                    params.set("q", term);
                  } else {
                    params.delete("q");
                  }
                  router.push(`/merchant/dashboard?${params.toString()}`, { scroll: false });
                  setMobileSearchOpen(false);
                } else if (term) {
                  if (config.role === "courier") {
                    router.push(`/courier/dashboard?tracking_id=${encodeURIComponent(term)}`);
                    setMobileSearchOpen(false);
                    event.currentTarget.blur();
                  } else if (config.role === "customer") {
                    router.push(`/customer/track?id=${encodeURIComponent(term)}`);
                  }
                }
              }
            }}
          />
          <button
            type="button"
            className="dashboard-mobile-search-trigger"
            aria-label={mobileSearchOpen ? "Close search" : "Open search"}
            aria-expanded={mobileSearchOpen}
            onClick={() => {
              if (mobileSearchOpen) {
                setMobileSearchOpen(false);
                searchRef.current?.blur();
              } else {
                setMobileSearchOpen(true);
              }
            }}
          >
            <Search aria-hidden="true" />
          </button>
        </div>

        <div className="dashboard-topbar-actions flex items-center gap-2">
          <ThemeToggle />
          {notificationSlot ?? <NotificationsPopover unreadCount={unreadNotifications} />}
          {userSlot}
        </div>
      </div>
    </header>
  );
}

export function NotificationsPopover({ unreadCount, messages, onRead }: {
  unreadCount: number;
  messages?: string[];
  onRead?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;

    const closeOnOutsideClick = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };

    document.addEventListener("pointerdown", closeOnOutsideClick);
    window.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOnOutsideClick);
      window.removeEventListener("keydown", closeOnEscape);
    };
  }, [open]);

  return (
    <div className="dashboard-notifications" ref={rootRef}>
      <button
        ref={triggerRef}
        type="button"
        className="dashboard-notifications-trigger"
        aria-label={`Notifications${unreadCount > 0 ? `, ${unreadCount} unread` : ""}`}
        aria-expanded={open}
        aria-controls="dashboard-notifications-popover"
        onClick={() => { setOpen((value) => !value); onRead?.(); }}
      >
        <Bell aria-hidden="true" />
        {unreadCount > 0 && <span className="dashboard-notification-dot" aria-hidden="true" />}
      </button>
      {open && (
        <div
          id="dashboard-notifications-popover"
          className="dashboard-notifications-popover"
          role="dialog"
          aria-label="Notifications"
        >
          <h2>Notifications</h2>
          <ul aria-live="polite">
            {messages?.length ? messages.map((message, index) => (
              <li key={index}>{message}</li>
            )) : unreadCount === 0 ? (
              <li>No new notifications</li>
            ) : (
              <li>{unreadCount} unread notification{unreadCount === 1 ? "" : "s"}</li>
            )}
          </ul>
        </div>
      )}
    </div>
  );
}

export function TopbarProfileLink({
  user,
  profileHref,
}: {
  user: DashboardUser;
  profileHref: string;
}) {
  const [isOpen, setIsOpen] = useState(false);
  const [isLoggingOut, startTransition] = useTransition();
  const rootRef = useRef<HTMLDivElement>(null);

  const initials = user.name
    .trim()
    .split(/\s+/)
    .map((part) => part[0])
    .join("")
    .toUpperCase()
    .slice(0, 2);

  useEffect(() => {
    if (!isOpen) return;

    const closeOnOutsideClick = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) {
        setIsOpen(false);
      }
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setIsOpen(false);
    };

    document.addEventListener("pointerdown", closeOnOutsideClick);
    window.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOnOutsideClick);
      window.removeEventListener("keydown", closeOnEscape);
    };
  }, [isOpen]);

  const handleLogout = () => {
    try {
      localStorage.removeItem("nexdrop_merchant_application");
    } catch {}
    startTransition(async () => {
      await logoutAction();
    });
  };

  const isCourier = user.roleLabel.toLowerCase() === "courier";
  const isCustomer = user.roleLabel.toLowerCase() === "customer";

  return (
    <div className="relative" ref={rootRef}>
      <Link
        href={profileHref}
        onClick={(e) => {
          e.preventDefault();
          setIsOpen((prev) => !prev);
        }}
        className="dashboard-user-link focus:outline-none cursor-pointer"
        aria-label="Open profile"
        aria-expanded={isOpen}
      >
        {user.avatarUrl ? (
          <Image
            src={user.avatarUrl}
            alt=""
            width={32}
            height={32}
            unoptimized
            className="dashboard-user-avatar"
          />
        ) : (
          <span className="dashboard-user-avatar" aria-hidden="true">
            {initials}
          </span>
        )}
        <span className="dashboard-user-copy">
          <span className="dashboard-user-name">{user.name}</span>
          <span className="dashboard-user-role">{user.roleLabel}</span>
        </span>
        <ChevronDown
          className={`w-3.5 h-3.5 text-gray-400 transition-transform duration-150 ${
            isOpen ? "rotate-180" : ""
          }`}
          aria-hidden="true"
        />
      </Link>

      {/* Account Popover Menu */}
      {isOpen && (
        <div
          className="absolute right-0 top-full mt-2 w-64 rounded-xl border border-[#E5E7EB] dark:border-[#1c422e] bg-white dark:bg-[#0e2419] p-2 shadow-2xl z-50 text-xs animate-in fade-in duration-150"
          role="menu"
        >
          {/* User Info Header */}
          <div className="p-3 border-b border-[#E5E7EB] dark:border-[#1c422e] bg-[#F8FAF8] dark:bg-[#143625] rounded-lg mb-1 flex items-center justify-between gap-2">
            <span className="font-bold text-gray-900 dark:text-gray-100 truncate text-sm">
              {user.name}
            </span>
            <span className="text-[11px] text-[#064E3B] dark:text-[#22c55e] font-semibold bg-emerald-100 dark:bg-emerald-950/60 px-2 py-0.5 rounded-full shrink-0">
              {user.roleLabel}
            </span>
          </div>

          {/* Navigation Links */}
          <div className="py-1 space-y-0.5">
            <Link
              href="/"
              onClick={() => setIsOpen(false)}
              className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-gray-700 dark:text-gray-300 hover:bg-[#F0FDF4] hover:text-[#064E3B] dark:hover:bg-[#143525] dark:hover:text-[#22c55e] font-medium transition-colors"
              role="menuitem"
            >
              <Home className="w-4 h-4 text-[#064E3B] dark:text-[#22c55e]" />
              <span>Return to Home Page</span>
            </Link>

            {isCustomer ? (
              <>
                <Link
                  href={profileHref || "/customer/profile"}
                  onClick={() => setIsOpen(false)}
                  className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-gray-700 dark:text-gray-300 hover:bg-[#F0FDF4] hover:text-[#064E3B] dark:hover:bg-[#143525] dark:hover:text-[#22c55e] font-medium transition-colors"
                  role="menuitem"
                >
                  <User className="w-4 h-4 text-gray-500 dark:text-gray-400" />
                  <span>Customer Profile</span>
                </Link>

                <Link
                  href="/customer/history"
                  onClick={() => setIsOpen(false)}
                  className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-gray-700 dark:text-gray-300 hover:bg-[#F0FDF4] hover:text-[#064E3B] dark:hover:bg-[#143525] dark:hover:text-[#22c55e] font-medium transition-colors"
                  role="menuitem"
                >
                  <Package className="w-4 h-4 text-gray-500 dark:text-gray-400" />
                  <span>All Shipments</span>
                </Link>
              </>
            ) : (
              <>
                <Link
                  href={isCourier ? "/courier/deliveries" : "/merchant/dashboard?tab=orders"}
                  onClick={() => setIsOpen(false)}
                  className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-gray-700 dark:text-gray-300 hover:bg-[#F0FDF4] hover:text-[#064E3B] dark:hover:bg-[#143525] dark:hover:text-[#22c55e] font-medium transition-colors"
                  role="menuitem"
                >
                  <Package className="w-4 h-4 text-gray-500 dark:text-gray-400" />
                  <span>{isCourier ? "Assigned Deliveries" : "All Shipments"}</span>
                </Link>

                {profileHref && (
                  <Link
                    href={profileHref}
                    onClick={() => setIsOpen(false)}
                    className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-gray-700 dark:text-gray-300 hover:bg-[#F0FDF4] hover:text-[#064E3B] dark:hover:bg-[#143525] dark:hover:text-[#22c55e] font-medium transition-colors"
                    role="menuitem"
                  >
                    <Key className="w-4 h-4 text-gray-500 dark:text-gray-400" />
                    <span>{isCourier ? "My Profile" : "API Keys & Integrations"}</span>
                  </Link>
                )}
              </>
            )}
          </div>

          <div className="border-t border-[#E5E7EB] dark:border-[#1c422e] my-1" />
          <ThemeToggleMenuItem />
          <div className="border-t border-[#E5E7EB] dark:border-[#1c422e] my-1" />

          {/* Sign Out Action */}
          <button
            type="button"
            disabled={isLoggingOut}
            onClick={handleLogout}
            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-red-600 dark:text-red-400 hover:bg-red-50 dark:hover:bg-red-950/40 font-semibold transition-colors text-left"
            role="menuitem"
          >
            <LogOut className="w-4 h-4 text-red-600 dark:text-red-400" />
            <span>{isLoggingOut ? "Signing out..." : "Log out"}</span>
          </button>
        </div>
      )}
    </div>
  );
}
