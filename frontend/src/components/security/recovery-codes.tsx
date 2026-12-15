"use client";

import { Check, Copy, Download } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";

export function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  const [copied, setCopied] = useState(false);
  const text = `FINORA recovery codes (each works once)\n\n${codes.join("\n")}\n`;
  return (
    <div className="space-y-4">
      <p className="text-[14px] text-muted">
        Save these codes somewhere safe. Each one signs you in once if you lose your authenticator. They won&apos;t be shown again.
      </p>
      <ul className="grid grid-cols-2 gap-2 rounded-[var(--radius-md)] bg-bg-sunken p-4 font-mono text-[14px] tabular">
        {codes.map((c) => <li key={c}>{c}</li>)}
      </ul>
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" size="sm" onClick={async () => { await navigator.clipboard.writeText(text); setCopied(true); }}>
          {copied ? <Check /> : <Copy />} {copied ? "Copied" : "Copy"}
        </Button>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => {
            const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
            const a = Object.assign(document.createElement("a"), { href: url, download: "finora-recovery-codes.txt" });
            a.click();
            URL.revokeObjectURL(url);
          }}
        >
          <Download /> Download
        </Button>
        <Button size="sm" className="ml-auto" onClick={onDone}>I&apos;ve saved them</Button>
      </div>
    </div>
  );
}
