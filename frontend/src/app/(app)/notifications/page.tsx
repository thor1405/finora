import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { NotificationsView } from "./view";

export const metadata: Metadata = { title: "Notifications" };

export default function Page() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <NotificationsView />
    </Suspense>
  );
}
