import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { VoiceView } from "./view";

export const metadata: Metadata = { title: "Voice logging" };

export default function Page() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <VoiceView />
    </Suspense>
  );
}
