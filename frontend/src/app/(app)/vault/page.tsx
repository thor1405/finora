import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { VaultView } from "./view";

export const metadata: Metadata = { title: "Document vault" };

export default function Page() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <VaultView />
    </Suspense>
  );
}
