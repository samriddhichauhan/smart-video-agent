import Link from "next/link";
import { cn } from "@/lib/utils";

export function Brand({ href = "/", className }: { href?: string; className?: string }) {
  return (
    <Link
      href={href}
      className={cn("flex items-center gap-2.5 rounded-md font-semibold tracking-tight outline-offset-4", className)}
    >
      <svg viewBox="0 0 32 32" className="size-7 shrink-0" aria-hidden="true">
        <rect width="32" height="32" rx="8" className="fill-[#17302a] dark:fill-[#24443b]" />
        <path d="M8 10h9M8 16h16M8 22h6" stroke="#f4f8f5" strokeWidth="2.5" strokeLinecap="round" />
        <path d="M20 7.5v5l4-2.5z" fill="#d5ee45" />
      </svg>
      AI Video Assistant
    </Link>
  );
}
