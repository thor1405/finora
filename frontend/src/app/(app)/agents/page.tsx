import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { AgentsView } from "./view";

export const metadata: Metadata = { title: "Agents & rules" };

export default function Page() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <AgentsView />
    </Suspense>
  );
}
