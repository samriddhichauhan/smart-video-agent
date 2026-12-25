"use client";

import { ChartNoAxesColumn, Clapperboard, House, ListChecks, LogOut, Plus, Settings } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Brand } from "@/components/brand";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { hardNavigate, session } from "@/lib/api";
import { useMe } from "@/lib/queries";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/dashboard", label: "Dashboard", icon: House, match: ["/dashboard"] },
  { href: "/submit", label: "New video", icon: Plus, match: ["/submit"] },
  { href: "/library", label: "Library", icon: Clapperboard, match: ["/library", "/videos"] },
  { href: "/quizzes", label: "Quizzes", icon: ListChecks, match: ["/quizzes", "/quiz"] },
  { href: "/progress", label: "Progress", icon: ChartNoAxesColumn, match: ["/progress"] },
  { href: "/settings", label: "Settings", icon: Settings, match: ["/settings"] },
];

export async function signOut() {
  await session.logout().catch(() => undefined);
  hardNavigate("/login");
}

function NavLinks({ mobile = false }: { mobile?: boolean }) {
  const pathname = usePathname();
  return NAV.map(({ href, label, icon: Icon, match }) => {
    const current = match.some((m) => pathname === m || pathname.startsWith(`${m}/`));
    return (
      <li key={href} className={mobile ? "flex-1" : undefined}>
        <Link
          href={href}
          aria-current={current ? "page" : undefined}
          className={cn(
            "flex items-center rounded-lg text-muted-foreground outline-none transition-colors hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50",
            mobile ? "h-14 flex-col justify-center gap-1 text-[0.7rem]" : "gap-3 px-3 py-2 text-sm font-medium hover:bg-accent",
            current && (mobile ? "font-semibold text-foreground" : "bg-accent text-foreground"),
          )}
        >
          <Icon className="size-[1.15rem]" aria-hidden="true" />
          {label}
        </Link>
      </li>
    );
  });
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const me = useMe();
  return (
    <div className="lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]">
      <a
        href="#main"
        className="sr-only z-50 rounded-lg bg-primary px-4 py-2 text-primary-foreground focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Skip to content
      </a>

      <aside className="sticky top-0 hidden h-dvh flex-col border-r px-3 py-5 lg:flex">
        <Brand href="/dashboard" className="px-3" />
        <nav aria-label="Main" className="mt-8">
          <ul className="space-y-1"><NavLinks /></ul>
        </nav>
        <div className="mt-auto space-y-3 border-t px-3 pt-4">
          {me.data ? (
            <div className="min-w-0 text-sm">
              {me.data.display_name && <p className="truncate font-medium">{me.data.display_name}</p>}
              <p className="truncate text-muted-foreground">{me.data.email}</p>
            </div>
          ) : (
            <Skeleton className="h-9" />
          )}
          <div className="-mx-2 flex items-center justify-between">
            <Button variant="ghost" size="sm" onClick={signOut}><LogOut /> Log out</Button>
            <ThemeToggle />
          </div>
        </div>
      </aside>

      <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b bg-background px-4 lg:hidden">
        <Brand href="/dashboard" />
        <ThemeToggle />
      </header>

      <main id="main" tabIndex={-1} className="mx-auto w-full max-w-7xl px-4 pt-6 pb-28 outline-none sm:px-6 lg:px-10 lg:py-10">
        {children}
      </main>

      <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-30 border-t bg-background pb-[env(safe-area-inset-bottom)] lg:hidden">
        <ul className="mx-auto flex max-w-lg px-1"><NavLinks mobile /></ul>
      </nav>
    </div>
  );
}
