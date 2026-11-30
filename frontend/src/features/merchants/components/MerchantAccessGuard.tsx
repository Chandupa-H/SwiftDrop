"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { supabase } from "@/lib/supabase/client";
import apiClient, { ApiError } from "@/lib/api-client";

export function MerchantAccessGuard({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [isApproved, setIsApproved] = useState(false);

  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    async function verify() {
      try {
        const { data } = await supabase.auth.getUser();
        if (!active) return;
        if (!data.user) {
          router.replace("/login?returnTo=/merchant/dashboard");
          return;
        }
        const status = await apiClient.getMerchantStatusMe();
        if (!active) return;
        localStorage.setItem("nexdrop_merchant_application", JSON.stringify({
          ...status, email: data.user.email
        }));
        if (status.approval_status === "approved") setIsApproved(true);
        else router.replace(`/merchant/application-status?id=${status.merchant_id}`);
      } catch (err) {
        if (!active) return;
        if (err instanceof ApiError && err.status === 404) {
          localStorage.removeItem("nexdrop_merchant_application");
          router.replace("/merchant/register");
        } else if (err instanceof ApiError && err.status === 401) {
          router.replace("/login?returnTo=/merchant/dashboard");
        } else setError("Unable to verify your merchant application.");
      }
    }
    void verify();
    return () => { active = false; };
  }, [router, attempt]);
  if (error) return <p role="alert">{error} <button onClick={() => {
    setError(""); setAttempt(n => n + 1);
  }}>Retry</button></p>;

  if (!isApproved) {
    return (
      <div className="min-h-screen bg-[#F1F5F1] flex items-center justify-center p-6">
        <div className="flex flex-col items-center gap-3">
          <div className="h-8 w-8 animate-spin rounded-full border-3 border-emerald-600 border-t-transparent" />
          <p className="text-xs text-gray-500 font-medium">Verifying merchant authorization…</p>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}

