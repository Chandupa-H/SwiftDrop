import { Suspense } from "react";
import {
  AssignedDeliveries,
  AssignedDeliveriesSkeleton,
} from "@/features/couriers/components/AssignedDeliveries";

export const metadata = {
  title: "Assigned Deliveries — SwiftDrop",
  description: "View and filter the deliveries assigned to you.",
};

export default function CourierDeliveriesPage() {
  return (
    <Suspense fallback={<AssignedDeliveriesSkeleton />}>
      <AssignedDeliveries />
    </Suspense>
  );
}
