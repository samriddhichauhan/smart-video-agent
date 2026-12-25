"use client";

import { ChevronRight, ListChecks } from "lucide-react";
import Link from "next/link";
import { EmptyState, ErrorState, PageHeader } from "@/components/states";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { LEVELS, quizTitle, shortDate } from "@/lib/format";
import { useQuizzes, useVideos } from "@/lib/queries";

export function QuizList() {
  const quizzes = useQuizzes();
  const videos = useVideos();
  return (
    <div className="max-w-3xl">
      <PageHeader title="Quizzes" description="Test yourself on the videos you’ve studied." />
      {quizzes.isPending ? (
        <div className="space-y-3" role="status" aria-label="Loading quizzes"><Skeleton className="h-16" /><Skeleton className="h-16" /><Skeleton className="h-16" /></div>
      ) : quizzes.isError ? (
        <ErrorState message={quizzes.error.message} onRetry={() => quizzes.refetch()} />
      ) : quizzes.data.length === 0 ? (
        <EmptyState icon={ListChecks} title="No quizzes yet" description="Ask for a quiz when you add a video, or create one from its study page.">
          <Link href="/submit" className={buttonVariants()}>Add video</Link>
        </EmptyState>
      ) : (
        <ul className="divide-y rounded-xl border bg-card">
          {quizzes.data.map((quiz) => (
            <li key={quiz.id}>
              <Link href={`/quiz/${quiz.id}`} className="flex items-center gap-4 rounded-xl px-4 py-4 outline-none hover:bg-accent/60 focus-visible:ring-3 focus-visible:ring-ring/50">
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{quizTitle(quiz, videos.data)}</span>
                  <span className="text-sm text-muted-foreground">{quiz.difficulty && `${LEVELS[quiz.difficulty]} · `}{shortDate(quiz.created_at)}</span>
                </span>
                <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
