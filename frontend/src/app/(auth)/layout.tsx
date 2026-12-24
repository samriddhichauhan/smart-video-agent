import { Brand } from "@/components/brand";
import { ThemeToggle } from "@/components/theme-toggle";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="flex h-20 items-center justify-between px-5 sm:px-8"><Brand /><ThemeToggle /></header>
      <main className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center px-5 pb-28">{children}</main>
    </div>
  );
}
