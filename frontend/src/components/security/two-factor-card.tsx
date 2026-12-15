"use client";

import { AnimatePresence, motion } from "motion/react";
import { ShieldCheck, ShieldOff } from "lucide-react";
import QRCode from "qrcode";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { PasswordInput } from "@/components/auth/password-input";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { useRegenerateCodes, useTotpConfirm, useTotpDisable, useTotpSetup } from "@/hooks/use-security";
import { ApiError } from "@/lib/api";
import { RecoveryCodes } from "./recovery-codes";

const errMsg = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong.");

export function TwoFactorCard({ enabled }: { enabled: boolean }) {
  const setup = useTotpSetup();
  const confirm = useTotpConfirm();
  const [qr, setQr] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const [reauth, setReauth] = useState<null | "disable" | "regenerate">(null);

  useEffect(() => {
    // QR is generated locally so the TOTP secret never leaves the browser.
    if (setup.data) QRCode.toDataURL(setup.data.provisioning_uri, { margin: 1, width: 200, errorCorrectionLevel: "M" }).then(setQr);
  }, [setup.data]);

  const inSetup = !enabled && setup.data && !codes;

  return (
    <Card spotlight={false} className="pb-6">
      <CardHeader
        title="Two-factor authentication"
        description="Protect sign-ins with a time-based code from an authenticator app."
        action={enabled ? <Badge tone="positive"><ShieldCheck className="size-3" /> Enabled</Badge> : <Badge tone="warning">Not enabled</Badge>}
      />
      <div className="mt-5 px-6">
        <AnimatePresence mode="wait" initial={false}>
          {codes ? (
            <motion.div key="codes" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
              <RecoveryCodes codes={codes} onDone={() => { setCodes(null); setup.reset(); }} />
            </motion.div>
          ) : inSetup ? (
            <motion.div key="setup" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="grid gap-6 sm:grid-cols-[200px_1fr]">
              <div className="grid size-[200px] place-items-center rounded-[var(--radius-md)] bg-white p-2">
                {/* eslint-disable-next-line @next/next/no-img-element -- local data: URL, nothing to optimise */}
                {qr ? <img src={qr} alt="QR code for your authenticator app" width={184} height={184} /> : <span className="skeleton size-full" />}
              </div>
              <form
                className="space-y-4"
                onSubmit={(e) => {
                  e.preventDefault();
                  confirm.mutate(code, {
                    onSuccess: (r) => { setCodes(r.recovery_codes); setCode(""); toast.success("Two-factor authentication enabled"); },
                    onError: (err) => toast.error(errMsg(err)),
                  });
                }}
              >
                <ol className="list-decimal space-y-1 pl-4 text-[14px] text-muted">
                  <li>Scan the QR code with an authenticator app.</li>
                  <li>Or enter this key manually: <code className="break-all rounded bg-bg-sunken px-1.5 py-0.5 text-[12px] text-fg">{setup.data!.secret}</code></li>
                  <li>Enter the 6-digit code it shows.</li>
                </ol>
                <Field label="Verification code" htmlFor="totp">
                  <Input id="totp" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} className="tabular tracking-[0.3em]" />
                </Field>
                <div className="flex gap-2">
                  <Button type="submit" loading={confirm.isPending} disabled={code.length !== 6}>Verify & enable</Button>
                  <Button type="button" variant="ghost" onClick={() => setup.reset()}>Cancel</Button>
                </div>
              </form>
            </motion.div>
          ) : enabled ? (
            <motion.div key="on" className="flex flex-wrap gap-2" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
              <Button variant="secondary" onClick={() => setReauth("regenerate")}>Regenerate recovery codes</Button>
              <Button variant="ghost" className="text-negative" onClick={() => setReauth("disable")}><ShieldOff /> Turn off</Button>
            </motion.div>
          ) : (
            <motion.div key="off" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
              <Button onClick={() => setup.mutate(undefined, { onError: (e) => toast.error(errMsg(e)) })} loading={setup.isPending}>
                <ShieldCheck /> Set up two-factor authentication
              </Button>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
      <ReauthModal mode={reauth} onClose={() => setReauth(null)} onCodes={setCodes} />
    </Card>
  );
}

function ReauthModal({ mode, onClose, onCodes }: { mode: null | "disable" | "regenerate"; onClose: () => void; onCodes: (c: string[]) => void }) {
  const disable = useTotpDisable();
  const regen = useRegenerateCodes();
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const pending = disable.isPending || regen.isPending;
  const close = () => { setPassword(""); setCode(""); onClose(); };

  return (
    <Modal
      open={mode !== null}
      onOpenChange={(o) => !o && close()}
      title={mode === "disable" ? "Turn off two-factor authentication" : "Regenerate recovery codes"}
      description={mode === "disable" ? "Your account will be protected by your password only." : "Your existing recovery codes will stop working."}
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const body = { password, totp_code: code };
          if (mode === "disable") {
            disable.mutate(body, { onSuccess: () => { toast.success("Two-factor authentication turned off"); close(); }, onError: (e2) => toast.error(errMsg(e2)) });
          } else {
            regen.mutate(body, { onSuccess: (r) => { onCodes(r.recovery_codes); close(); }, onError: (e2) => toast.error(errMsg(e2)) });
          }
        }}
      >
        <Field label="Password" htmlFor="reauth-pw"><PasswordInput id="reauth-pw" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        <Field label="Authenticator code" htmlFor="reauth-code">
          <Input id="reauth-code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} className="tabular tracking-[0.3em]" />
        </Field>
        <Button type="submit" className="w-full" variant={mode === "disable" ? "danger" : "primary"} loading={pending} disabled={!password || code.length !== 6}>
          Confirm
        </Button>
      </form>
    </Modal>
  );
}
