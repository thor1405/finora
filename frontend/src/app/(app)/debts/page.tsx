import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { DebtsView } from "./view";

export const metadata: Metadata = { title: "Debts & EMIs" };

export default function Page() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <DebtsView />
    </Suspense>
  );
}
