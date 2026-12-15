import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { TransactionsView } from "./view";

export const metadata: Metadata = { title: "Transactions" };

export default function Page() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <TransactionsView />
    </Suspense>
  );
}
