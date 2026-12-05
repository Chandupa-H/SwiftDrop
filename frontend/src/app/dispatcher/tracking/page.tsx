import { WelcomeHeader } from "@/components/dashboard";
import { LiveTrackingView } from "@/features/dispatcher/components/LiveTrackingView";

export const metadata = {
  title: "Live Tracking — Dispatcher | SwiftDrop",
  description:
    "Monitor live courier GPS locations and active delivery routes in real time.",
};

export default function DispatcherLiveTrackingPage() {
  return (
    <div className="space-y-6">
      <WelcomeHeader
        greeting="Real-Time Fleet Map"
        name="Live Parcel Tracking"
        subtitle="Track active couriers, live GPS positions, and driving routes across assigned deliveries."
      />
      <LiveTrackingView />
    </div>
  );
}
