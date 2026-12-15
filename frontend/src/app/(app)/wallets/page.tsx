import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { WalletsView } from "./view";

export const metadata: Metadata = { title: "Wallets" };

export default function Page() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <WalletsView />
    </Suspense>
  );
}
