import Link from "next/link";
import { Logo } from "@/components/brand/logo";
import { AmbientBackground } from "@/components/visuals/ambient-background";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="relative flex min-h-dvh flex-col">
      <AmbientBackground />
      <header className="px-6 pt-6">
        <Link href="/" aria-label="FINORA home" className="inline-block"><Logo /></Link>
      </header>
      <main id="main" className="flex flex-1 items-center justify-center px-4 py-10">
        {children}
      </main>
    </div>
  );
}
