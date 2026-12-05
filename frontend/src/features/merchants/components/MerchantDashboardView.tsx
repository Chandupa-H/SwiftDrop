"use client";

import { useState, useEffect, useMemo } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { CheckCircle2, LayoutDashboard, Package, PlusCircle, Key, Webhook, X } from "lucide-react";
import type { MerchantOrder, ApiCredentials, WebhookConfig, WebhookDeliveryLog } from "../types";
import {
  INITIAL_ORDERS,
  MOCK_API_CREDENTIALS,
  calculateMerchantKpis,
} from "../data/mock-merchant-data";
import apiClient from "@/lib/api-client";
import { OverviewTab } from "./tabs/OverviewTab";
import { OrdersTab } from "./tabs/OrdersTab";
import { CreateOrderTab } from "./tabs/CreateOrderTab";
import { ApiTab } from "./tabs/ApiTab";
import { WebhooksTab } from "./tabs/WebhooksTab";
import { ParcelDetailModal } from "./ParcelDetailModal";
import { MerchantProfileView } from "./MerchantProfileView";
import { useMerchantNotifications } from "./MerchantNotifications";

type ActiveTab = "overview" | "orders" | "create" | "api" | "webhooks" | "profile";

export function MerchantDashboardView() {
  const searchParams = useSearchParams();
  const router = useRouter();

  // Read initial tab from search param
  const initialTabParam = searchParams.get("tab") as ActiveTab | null;
  const searchQuery = searchParams.get("q") || "";
  const [activeTab, setActiveTab] = useState<ActiveTab>(
    searchQuery
      ? "orders"
      : initialTabParam && ["overview", "orders", "create", "api", "webhooks", "profile"].includes(initialTabParam)
        ? initialTabParam
        : "overview"
  );

  // Sync state if query changes
  useEffect(() => {
    const tabParam = searchParams.get("tab") as ActiveTab | null;
    const qParam = searchParams.get("q");
    if (qParam) {
      setActiveTab("orders");
    } else if (tabParam && ["overview", "orders", "create", "api", "webhooks", "profile"].includes(tabParam)) {
      setActiveTab(tabParam);
    }
  }, [searchParams]);

  const handleTabChange = (tab: ActiveTab) => {
    setActiveTab(tab);
    router.replace(`/merchant/dashboard?tab=${tab}`, { scroll: false });
  };

  // State: Orders, Credentials, Webhooks, Selected Order for Modal
  const [orders, setOrders] = useState<MerchantOrder[]>(INITIAL_ORDERS);
  const [credentials, setCredentials] = useState<ApiCredentials>(MOCK_API_CREDENTIALS);
  const [webhookConfig, setWebhookConfig] = useState<WebhookConfig>();
  const [webhookLogs, setWebhookLogs] = useState<WebhookDeliveryLog[]>([]);
  const [webhookLoadError, setWebhookLoadError] = useState("");
  const [webhookLoadAttempt, setWebhookLoadAttempt] = useState(0);
  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null);
  const [successBanner, setSuccessBanner] = useState<string | null>(null);
  const [merchantId, setMerchantId] = useState<string>("me");

  // Dynamic Merchant details resolution (from login/registration or API)
  const [merchantProfile, setMerchantProfile] = useState<{
    businessName: string;
  }>({
    businessName: "Merchant Portal",
  });

  useEffect(() => {
    let merchantIdToFetch = "me";
    try {
      const stored = localStorage.getItem("nexdrop_merchant_application");
      if (!stored) {
        // Not registered -> redirect to registration form
        router.replace("/merchant/register");
        return;
      }
      const parsed = JSON.parse(stored);
      if (parsed.approval_status !== "approved") {
        // Registered but not approved yet -> redirect to status page
        router.replace(
          parsed.merchant_id
            ? `/merchant/application-status?id=${parsed.merchant_id}`
            : "/merchant/application-status"
        );
        return;
      }
      if (parsed.business_name) {
        setMerchantProfile({
          businessName: parsed.business_name,
        });
      }
      if (parsed.merchant_id) {
        const mId = String(parsed.merchant_id);
        merchantIdToFetch = mId;
        setMerchantId(mId);
      }
    } catch {
      // Ignore localStorage parse errors
    }

    let isMounted = true;

    async function loadLiveData() {
      try {
        const [liveOrders, liveCreds, liveWh, liveLogs] = await Promise.allSettled([
          apiClient.getMerchantOrders(merchantIdToFetch),
          apiClient.getMerchantCredentials(merchantIdToFetch),
          apiClient.getMerchantWebhooks("me"),
          apiClient.getMerchantWebhookLogs("me"),
        ]);

        if (!isMounted) return;

        if (liveOrders.status === "fulfilled" && Array.isArray(liveOrders.value)) {
          setOrders(liveOrders.value);
        }
        if (liveCreds.status === "fulfilled" && liveCreds.value?.liveKey) {
          setCredentials(liveCreds.value);
          if (liveCreds.value.businessName) {
            setMerchantProfile((prev) => ({
              ...prev,
              businessName: liveCreds.value.businessName,
            }));
          }
        }
        if (liveWh.status === "fulfilled" && liveLogs.status === "fulfilled") {
          setWebhookConfig(liveWh.value);
          setWebhookLoadError("");
        } else {
          setWebhookLoadError("Could not load your webhook settings or delivery history.");
        }
        if (liveLogs.status === "fulfilled" && Array.isArray(liveLogs.value)) {
          setWebhookLogs(liveLogs.value);
        }
      } catch {
        // Retain initial seed data if backend is unreachable
      }
    }

    loadLiveData();

    return () => {
      isMounted = false;
    };
  }, [webhookLoadAttempt, router]);

  useEffect(() => {
    let intervalId: number | undefined;
    let isMounted = true;
    let requestInFlight = false;

    const refreshOrders = async () => {
      if (document.visibilityState !== "visible" || requestInFlight) return;
      requestInFlight = true;
      try {
        const latestOrders = await apiClient.getMerchantOrders(merchantId);
        if (isMounted && Array.isArray(latestOrders)) {
          setOrders(latestOrders);
        }
      } catch (error) {
        console.error("Failed to refresh merchant orders", error);
      } finally {
        requestInFlight = false;
      }
    };

    const stopPolling = () => {
      if (intervalId !== undefined) {
        window.clearInterval(intervalId);
        intervalId = undefined;
      }
    };

    const startPolling = () => {
      stopPolling();
      if (document.visibilityState === "visible") {
        intervalId = window.setInterval(() => {
          void refreshOrders();
        }, 10_000);
      }
    };

    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        void refreshOrders();
        startPolling();
      } else {
        stopPolling();
      }
    };

    const handleWindowFocus = () => {
      if (document.visibilityState === "visible") {
        void refreshOrders();
        apiClient
          .getMerchantCredentials(merchantId)
          .then((fresh) => {
            if (isMounted && fresh?.liveKey) {
              setCredentials(fresh);
            }
          })
          .catch(() => {});
      }
    };

    document.addEventListener("visibilitychange", handleVisibilityChange);
    window.addEventListener("focus", handleWindowFocus);
    startPolling();

    return () => {
      isMounted = false;
      stopPolling();
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      window.removeEventListener("focus", handleWindowFocus);
    };
  }, [merchantId]);

  const { syncOrders } = useMerchantNotifications();

  useEffect(() => {
    syncOrders(orders);
  }, [orders, syncOrders]);

  useEffect(() => {
    if (activeTab !== "api") return;
    let mounted = true;
    apiClient
      .getMerchantCredentials(merchantId)
      .then((fresh) => {
        if (mounted && fresh?.liveKey) {
          setCredentials(fresh);
        }
      })
      .catch(() => {});
    return () => {
      mounted = false;
    };
  }, [activeTab, merchantId]);

  const selectedOrder = orders.find((order) => order.id === selectedOrderId) ?? null;
  const kpis = useMemo(() => calculateMerchantKpis(orders), [orders]);

  const handleOrderCreated = (newOrder: MerchantOrder) => {
    setOrders((prev) => [newOrder, ...prev]);
    setSuccessBanner(`Shipment ${newOrder.trackingNumber} successfully created and registered!`);
    handleTabChange("orders");
    setTimeout(() => setSuccessBanner(null), 5000);
  };

  return (
    <div className="space-y-6">
      {/* Success Notification Banner */}
      {successBanner && (
        <div className="p-4 bg-emerald-50 border border-emerald-300 rounded-xl text-emerald-900 text-xs font-semibold flex items-center justify-between shadow-sm animate-in fade-in">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-600" />
            <span>{successBanner}</span>
          </div>
          <button
            onClick={() => setSuccessBanner(null)}
            className="text-emerald-700 hover:text-emerald-900 text-sm font-bold p-1"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {activeTab !== "profile" && (
        <div className="bg-white border border-[#E5E7EB] rounded-xl p-1.5 shadow-sm flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1">
            <button
              onClick={() => handleTabChange("overview")}
              className={`px-4 py-2 rounded-lg text-xs font-bold transition-all flex items-center gap-1.5 ${activeTab === "overview"
                  ? "bg-[#064E3B] text-white shadow-sm"
                  : "text-gray-600 hover:text-gray-900 hover:bg-[#F8FAF8]"
                }`}
            >
              <LayoutDashboard className="w-3.5 h-3.5" />
              <span>Overview</span>
            </button>

            <button
              onClick={() => handleTabChange("orders")}
              className={`px-4 py-2 rounded-lg text-xs font-bold transition-all flex items-center gap-1.5 ${activeTab === "orders"
                  ? "bg-[#064E3B] text-white shadow-sm"
                  : "text-gray-600 hover:text-gray-900 hover:bg-[#F8FAF8]"
                }`}
            >
              <Package className="w-3.5 h-3.5" />
              <span>All Shipments</span>
              <span
                className={`px-1.5 py-0.2 rounded-full text-[10px] ${activeTab === "orders"
                    ? "bg-white/20 text-white"
                    : "bg-gray-200 text-gray-700"
                  }`}
              >
                {orders.length}
              </span>
            </button>

            <button
              onClick={() => handleTabChange("create")}
              className={`px-4 py-2 rounded-lg text-xs font-bold transition-all flex items-center gap-1.5 ${activeTab === "create"
                  ? "bg-[#064E3B] text-white shadow-sm"
                  : "text-gray-600 hover:text-gray-900 hover:bg-[#F8FAF8]"
                }`}
            >
              <PlusCircle className="w-3.5 h-3.5" />
              <span>New Shipment</span>
            </button>

            <button
              onClick={() => handleTabChange("api")}
              className={`px-4 py-2 rounded-lg text-xs font-bold transition-all flex items-center gap-1.5 ${activeTab === "api"
                  ? "bg-[#064E3B] text-white shadow-sm"
                  : "text-gray-600 hover:text-gray-900 hover:bg-[#F8FAF8]"
                }`}
            >
              <Key className="w-3.5 h-3.5" />
              <span>API Keys & Docs</span>
            </button>

            <button
              onClick={() => handleTabChange("webhooks")}
              className={`px-4 py-2 rounded-lg text-xs font-bold transition-all flex items-center gap-1.5 ${activeTab === "webhooks"
                  ? "bg-[#064E3B] text-white shadow-sm"
                  : "text-gray-600 hover:text-gray-900 hover:bg-[#F8FAF8]"
                }`}
            >
              <Webhook className="w-3.5 h-3.5" />
              <span>Webhooks</span>
            </button>

          </div>

          <div className="hidden sm:flex items-center gap-2 pr-3">
            <span className="w-2 h-2 rounded-full bg-[#16A34A] animate-pulse" />
            <span className="text-[11px] font-medium text-[#064E3B]">
              Fleet System Online
            </span>
          </div>
        </div>
      )}

      {/* Active Tab View */}
      {activeTab === "overview" && (
        <OverviewTab
          orders={orders}
          kpis={kpis}
          credentials={credentials}
          webhookConfig={webhookConfig}
          onSelectOrder={(ord) => setSelectedOrderId(ord.id)}
          onNavigateTab={handleTabChange}
        />
      )}

      {activeTab === "orders" && (
        <OrdersTab
          orders={orders}
          kpis={kpis}
          initialSearch={searchQuery}
          onSelectOrder={(ord) => setSelectedOrderId(ord.id)}
          onNavigateCreate={() => handleTabChange("create")}
        />
      )}

      {activeTab === "create" && (
        <CreateOrderTab
          onOrderCreated={handleOrderCreated}
          onCancel={() => handleTabChange("orders")}
        />
      )}

      {activeTab === "api" && (
        <ApiTab
          merchantId={merchantId}
          credentials={credentials}
          onKeyRegenerated={(newCreds) => setCredentials(newCreds)}
        />
      )}

      {activeTab === "webhooks" && webhookLoadError && (
        <div role="alert">{webhookLoadError} <button onClick={() => setWebhookLoadAttempt(n => n + 1)}>Retry</button></div>
      )}
      {activeTab === "webhooks" && !webhookLoadError && !webhookConfig && <p>Loading webhook settings…</p>}
      {activeTab === "webhooks" && !webhookLoadError && webhookConfig && (
        <WebhooksTab
          onSaved={setWebhookConfig}
          merchantId="me"
          initialConfig={webhookConfig}
          initialLogs={webhookLogs}
        />
      )}

      {activeTab === "profile" && <MerchantProfileView />}

      {/* Parcel Detail / Tracking Journey Modal */}
      <ParcelDetailModal
        order={selectedOrder}
        onClose={() => setSelectedOrderId(null)}
        merchantName={merchantProfile.businessName}
      />
    </div>
  );
}
