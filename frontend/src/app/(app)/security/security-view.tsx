"use client";

import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { AuditCard } from "@/components/security/audit-card";
import { DataCard } from "@/components/security/data-card";
import { PasswordCard } from "@/components/security/password-card";
import { SessionsCard } from "@/components/security/sessions-card";
import { TwoFactorCard } from "@/components/security/two-factor-card";
import { useSession } from "@/hooks/use-session";

export function SecurityView() {
  const { data: user } = useSession();
  if (!user) return <PageSkeleton />;
  return (
    <>
      <PageHeader title="Security centre" description="Control how your account is protected and who is signed in." />
      <div className="grid gap-4 xl:grid-cols-[1.25fr_1fr]">
        <div className="space-y-4">
          <TwoFactorCard enabled={user.totp_enabled} />
          <PasswordCard />
          <DataCard totpEnabled={user.totp_enabled} />
        </div>
        <div className="space-y-4">
          <SessionsCard />
          <AuditCard />
        </div>
      </div>
    </>
  );
}
