import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { SharedView } from "./view";

export const metadata: Metadata = { title: "Shared expenses" };

export default function Page() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <SharedView />
    </Suspense>
  );
}
