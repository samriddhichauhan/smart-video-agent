import type { Metadata } from "next";
import { SubmitVideo } from "@/components/app/submit-video";

export const metadata: Metadata = { title: "New video" };

export default async function Page({ searchParams }: PageProps<"/submit">) {
  const { url, job } = await searchParams;
  const text = (value?: string | string[]) => (typeof value === "string" ? value : undefined);
  return <SubmitVideo initialUrl={text(url)} jobId={text(job)} />;
}
