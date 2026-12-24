"use client";

import { ListChecks, RefreshCw } from "lucide-react";
import { QuizPlayer } from "@/components/quiz/quiz-player";
import { ErrorState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { GeneratePrompt, GenerateStatus, PanelSkeleton } from "@/components/workspace/generate";
import { useGenerate } from "@/lib/queries";
import type { Quiz } from "@/lib/types";

export function QuizPanel({ quiz, loading, error, onRetry, videoId, transcriptId }: {
  quiz?: Quiz; loading: boolean; error: Error | null; onRetry: () => void; videoId: string; transcriptId?: string;
}) {
  const generation = useGenerate("quiz", videoId, transcriptId);
  if (error) return <ErrorState message={error.message} onRetry={onRetry} />;
  if (loading) return <PanelSkeleton label="Loading quiz" />;
  if (!quiz) {
    return (
      <GeneratePrompt
        generation={generation} disabled={!transcriptId} icon={ListChecks} title="No quiz yet"
        description="Create multiple-choice questions from the transcript and test yourself." action="Create quiz"
      />
    );
  }
  return (
    <div>
      <QuizPlayer key={quiz.id} quiz={quiz} />
      <div className="mt-8 flex flex-wrap items-center gap-3 border-t pt-4">
        <Button variant="outline" size="sm" disabled={generation.busy || !transcriptId} onClick={generation.start}><RefreshCw /> Create a new quiz</Button>
        <GenerateStatus generation={generation} />
      </div>
    </div>
  );
}
