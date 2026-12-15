import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { SubscriptionsView } from "./view";

export const metadata: Metadata = { title: "Subscriptions" };

export default function Page() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <SubscriptionsView />
    </Suspense>
  );
}
