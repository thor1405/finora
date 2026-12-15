import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { GoalsView } from "./view";

export const metadata: Metadata = { title: "Goals" };

export default function Page() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <GoalsView />
    </Suspense>
  );
}
