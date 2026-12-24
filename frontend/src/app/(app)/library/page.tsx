import type { Metadata } from "next";
import { Library } from "@/components/app/library";

export const metadata: Metadata = { title: "Library" };

export default function Page() {
  return <Library />;
}
