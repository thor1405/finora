import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { InsightsView } from "./view";

export const metadata: Metadata = { title: "Insights lab" };

export default function Page() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <InsightsView />
    </Suspense>
  );
}
