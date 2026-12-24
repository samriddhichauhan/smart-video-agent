"use client";

import { NotebookText, RefreshCw } from "lucide-react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { ErrorState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { GeneratePrompt, GenerateStatus, PanelSkeleton } from "@/components/workspace/generate";
import { PROSE } from "@/components/workspace/prose";
import { useGenerate } from "@/lib/queries";
import type { Summary } from "@/lib/types";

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
