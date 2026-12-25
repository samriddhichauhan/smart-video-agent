"use client";

import Link from "next/link";
import { QuizPlayer } from "@/components/quiz/quiz-player";
import { ErrorState, PageHeader } from "@/components/states";
import { buttonVariants } from "@/components/ui/button";
import { PanelSkeleton } from "@/components/workspace/generate";
import { LEVELS, plural, quizTitle } from "@/lib/format";
import { useQuiz, useVideos } from "@/lib/queries";

export function QuizPage({ id }: { id: string }) {
  const quiz = useQuiz(id);
  const videos = useVideos();
  if (quiz.isPending) return <div className="max-w-2xl"><PanelSkeleton label="Loading quiz" /></div>;
  if (quiz.isError) return <ErrorState title="This quiz isn’t available" message={quiz.error.message} onRetry={() => quiz.refetch()} />;
  return (
    <div className="max-w-2xl">
      <PageHeader title={quizTitle(quiz.data, videos.data)} description={`${quiz.data.difficulty ? `${LEVELS[quiz.data.difficulty]} · ` : ""}${plural(quiz.data.questions.length, "question")}`}>
        {quiz.data.video_id && <Link href={`/videos/${quiz.data.video_id}`} className={buttonVariants({ variant: "outline" })}>Open video</Link>}
      </PageHeader>
      <QuizPlayer key={id} quiz={quiz.data} />
    </div>
  );
}
