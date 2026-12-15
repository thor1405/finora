import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { TwinView } from "./view";

export const metadata: Metadata = { title: "Digital twin" };

export default function Page() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <TwinView />
    </Suspense>
  );
}
