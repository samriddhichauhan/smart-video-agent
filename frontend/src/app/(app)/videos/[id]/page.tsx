import type { Metadata } from "next";
import { Workspace } from "@/components/workspace/workspace";

export const metadata: Metadata = { title: "Study" };

export default async function Page({ params, searchParams }: PageProps<"/videos/[id]">) {
  const { id } = await params;
  const { tab } = await searchParams;
  return <Workspace key={id} id={id} initialTab={typeof tab === "string" ? tab : undefined} />;
}
