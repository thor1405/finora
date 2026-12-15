import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { HelpView } from "./view";

export const metadata: Metadata = { title: "Help" };

export default function Page() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <HelpView />
    </Suspense>
  );
}
