"use client";

import { NotebookText, RefreshCw } from "lucide-react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { ErrorState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { GeneratePrompt, GenerateStatus, PanelSkeleton } from "@/components/workspace/generate";
import { useGenerate } from "@/lib/queries";
import type { Summary } from "@/lib/types";

const PROSE = [
  "max-w-prose leading-relaxed break-words",
  "[&_h1]:mt-7 [&_h1]:mb-2 [&_h1]:text-lg [&_h1]:font-semibold [&_h2]:mt-7 [&_h2]:mb-2 [&_h2]:text-lg [&_h2]:font-semibold",
  "[&_h3]:mt-5 [&_h3]:mb-1.5 [&_h3]:font-semibold [&_h4]:mt-4 [&_h4]:font-semibold [&_p]:my-3 [&_hr]:my-6",
  "[&_ul]:my-3 [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:my-3 [&_ol]:list-decimal [&_ol]:pl-5 [&_li]:my-1 [&_li]:marker:text-muted-foreground",
  "[&_a]:underline [&_a]:underline-offset-4 [&_blockquote]:border-l-2 [&_blockquote]:pl-4 [&_code]:font-mono [&_code]:text-[0.9em]",
  "[&_pre]:overflow-x-auto [&_pre]:rounded-lg [&_pre]:bg-muted [&_pre]:p-3 [&_table]:my-4 [&_table]:block [&_table]:overflow-x-auto [&_td]:border [&_td]:px-3 [&_td]:py-1.5 [&_th]:border [&_th]:px-3 [&_th]:py-1.5 [&_th]:text-left",
  "[&>*:first-child]:mt-0",
].join(" ");

export function SummaryPanel({ summary, loading, error, onRetry, videoId, transcriptId }: {
  summary?: Summary; loading: boolean; error: Error | null; onRetry: () => void; videoId: string; transcriptId?: string;
}) {
  const generation = useGenerate("summary", videoId, transcriptId);
  if (error) return <ErrorState message={error.message} onRetry={onRetry} />;
  if (loading) return <PanelSkeleton label="Loading summary" />;
  if (!summary) {
    return (
      <GeneratePrompt
        generation={generation} disabled={!transcriptId} icon={NotebookText} title="No summary yet"
        description="Create one from the transcript, with key points and important concepts." action="Create summary"
      />
    );
  }
  return (
    <div>
      {/* No raw HTML plugin: any HTML in the model's output is shown as text. Images are dropped. */}
      <div className={PROSE}><Markdown remarkPlugins={[remarkGfm]} disallowedElements={["img"]}>{summary.content}</Markdown></div>
      <div className="mt-8 flex flex-wrap items-center gap-3 border-t pt-4">
        <Button variant="outline" size="sm" disabled={generation.busy || !transcriptId} onClick={generation.start}><RefreshCw /> Write a new version</Button>
        <GenerateStatus generation={generation} />
      </div>
    </div>
  );
}
