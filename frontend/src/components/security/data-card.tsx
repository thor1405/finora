"use client";

import { Download, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import { PasswordInput } from "@/components/auth/password-input";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { useDeleteAccount } from "@/hooks/use-security";
import { API_BASE, ApiError } from "@/lib/api";

const PHRASE = "DELETE MY ACCOUNT";

export function DataCard({ totpEnabled }: { totpEnabled: boolean }) {
  const [exporting, setExporting] = useState(false);
  const [open, setOpen] = useState(false);

  async function exportData() {
    setExporting(true);
    try {
      const res = await fetch(`${API_BASE}/account/export`, { credentials: "same-origin" });
      if (!res.ok) throw new Error((await res.json().catch(() => null))?.error?.message ?? "Export failed");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const name = res.headers.get("content-disposition")?.match(/filename="(.+)"/)?.[1] ?? "finora-export.json";
      Object.assign(document.createElement("a"), { href: url, download: name }).click();
      URL.revokeObjectURL(url);
      toast.success("Your data export has downloaded");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Export failed");
    } finally {
      setExporting(false);
    }
  }

  return (
    <Card spotlight={false} className="pb-6">
      <CardHeader title="Your data" description="You own your data. Take it with you or erase it." />
      <div className="mt-5 flex flex-wrap gap-3 px-6">
        <Button variant="secondary" onClick={exportData} loading={exporting}><Download /> Export all data (JSON)</Button>
        <Button variant="ghost" className="text-negative" onClick={() => setOpen(true)}><Trash2 /> Delete account</Button>
      </div>
      <DeleteModal open={open} onOpenChange={setOpen} totpEnabled={totpEnabled} />
    </Card>
  );
}

function DeleteModal({ open, onOpenChange, totpEnabled }: { open: boolean; onOpenChange: (v: boolean) => void; totpEnabled: boolean }) {
  const del = useDeleteAccount();
  const router = useRouter();
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [phrase, setPhrase] = useState("");
  return (
    <Modal open={open} onOpenChange={onOpenChange} title="Delete your account" description="This permanently erases your profile and all financial data. It cannot be undone.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          del.mutate(
            { password, totp_code: totpEnabled ? code : undefined, confirm: phrase },
            {
              onSuccess: () => { toast.success("Your account has been deleted"); router.replace("/"); },
              onError: (err) => toast.error(err instanceof ApiError ? err.message : "Couldn't delete account"),
            },
          );
        }}
      >
        <Field label="Password" htmlFor="del-pw"><PasswordInput id="del-pw" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        {totpEnabled && (
          <Field label="Authenticator code" htmlFor="del-code">
            <Input id="del-code" inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} className="tabular tracking-[0.3em]" />
          </Field>
        )}
        <Field label={`Type “${PHRASE}” to confirm`} htmlFor="del-phrase">
          <Input id="del-phrase" autoComplete="off" value={phrase} onChange={(e) => setPhrase(e.target.value)} />
        </Field>
        <Button type="submit" variant="danger" className="w-full" loading={del.isPending} disabled={phrase !== PHRASE || !password || (totpEnabled && code.length !== 6)}>
          Permanently delete account
        </Button>
      </form>
    </Modal>
  );
}
