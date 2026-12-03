import { getDashboardConfig } from "@/lib/dashboard/registry";
import { DashboardShell } from "@/components/dashboard";
import { CourierBell } from "@/features/couriers/components/CourierBell";
import { CourierUpdates } from "@/features/couriers/components/CourierUpdates";
import { TopbarUser } from "@/features/couriers/components/TopbarUser";

export default function CourierLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  // TODO(platform): resolve the role from the session + courier guard via shared auth
  const config = getDashboardConfig("courier");

  return (
    <CourierUpdates>
      <DashboardShell
        notificationSlot={<CourierBell />}
        config={config}
        userSlot={
          <TopbarUser profileHref={config.profileHref ?? `${config.basePath}/profile`} />
        }
      >
        {children}
      </DashboardShell>
    </CourierUpdates>
  );
}
