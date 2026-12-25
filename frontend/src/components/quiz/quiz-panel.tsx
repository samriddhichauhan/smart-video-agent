"use client";

import { ListChecks, RefreshCw } from "lucide-react";
import { Choice } from "@/components/choice";
import { QuizPlayer } from "@/components/quiz/quiz-player";
import { ErrorState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { GeneratePrompt, GenerateStatus, PanelSkeleton } from "@/components/workspace/generate";
import { LEVELS } from "@/lib/format";
import { useGenerate } from "@/lib/queries";
import type { Difficulty, Quiz } from "@/lib/types";

export function QuizPanel({ quiz, loading, error, onRetry, videoId, transcriptId, level, onLevel }: {
  quiz?: Quiz; loading: boolean; error: Error | null; onRetry: () => void; videoId: string; transcriptId?: string;
  level: Difficulty | null; onLevel: (level: Difficulty) => void;
}) {
  const generation = useGenerate("quiz", videoId, transcriptId, { difficulty: level ?? "medium" });
  if (error) return <ErrorState message={error.message} onRetry={onRetry} />;
  return (
    <div>
      <Choice label="Level" name="quiz-level" options={LEVELS} value={level} onChange={onLevel} className="mb-6" />
      {loading ? (
        <PanelSkeleton label="Loading quiz" />
      ) : !quiz ? (
        <GeneratePrompt
          generation={generation} disabled={!transcriptId} icon={ListChecks} title="No quiz yet"
          description="Create multiple-choice questions from the transcript and test yourself." action="Create quiz"
        />
      ) : (
        <>
          <QuizPlayer key={quiz.id} quiz={quiz} />
          <div className="mt-8 flex flex-wrap items-center gap-3 border-t pt-4">
            <Button variant="outline" size="sm" disabled={generation.busy || !transcriptId} onClick={() => generation.start(true)}><RefreshCw /> Create a new quiz</Button>
            <GenerateStatus generation={generation} />
          </div>
        </>
      )}
    </div>
  );
}
