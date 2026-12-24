import Link from "next/link";
import { Brand } from "@/components/brand";
import { buttonVariants } from "@/components/ui/button";

export default function NotFound() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center gap-4 px-6">
      <Brand />
      <h1 className="mt-6 text-3xl font-semibold">There’s no page here</h1>
      <p className="text-muted-foreground">The link may be old, or the address may have a typo.</p>
      <Link href="/dashboard" className={buttonVariants({ className: "self-start" })}>Go to your dashboard</Link>
    </main>
  );
}
