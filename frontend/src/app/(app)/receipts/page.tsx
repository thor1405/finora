import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { ReceiptsView } from "./view";

export const metadata: Metadata = { title: "Receipts" };

export default function Page() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <ReceiptsView />
    </Suspense>
  );
}
