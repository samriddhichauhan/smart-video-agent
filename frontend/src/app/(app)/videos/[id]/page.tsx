import type { Metadata } from "next";
import { Workspace } from "@/components/workspace/workspace";

export const metadata: Metadata = { title: "Study" };

export default async function Page({ params }: PageProps<"/videos/[id]">) {
  const { id } = await params;
  return <Workspace key={id} id={id} />;
}
