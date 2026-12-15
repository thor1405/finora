import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { MoneyMapView } from "./view";

export const metadata: Metadata = { title: "Money map" };

export default function Page() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <MoneyMapView />
    </Suspense>
  );
}
