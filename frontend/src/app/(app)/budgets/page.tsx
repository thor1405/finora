import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { BudgetsView } from "./view";

export const metadata: Metadata = { title: "Budgets" };

export default function Page() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <BudgetsView />
    </Suspense>
  );
}
