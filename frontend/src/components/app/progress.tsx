"use client";

import { ChartNoAxesColumn } from "lucide-react";
import Link from "next/link";
import { EmptyState, ErrorState, PageHeader } from "@/components/states";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { LEVELS, plural, videoTitle } from "@/lib/format";
import { useProgress } from "@/lib/queries";
import type { ActivityDay, Progress } from "@/lib/types";
import { cn } from "@/lib/utils";

export function ProgressView() {
  const progress = useProgress();
  return (
    <>
      <PageHeader title="Progress" description="What you’ve reviewed, and what to go over next." />
      {progress.isPending ? (
        <div className="space-y-6" role="status" aria-label="Loading progress">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-24" />)}</div>
          <Skeleton className="h-56" />
        </div>
      ) : progress.isError ? (
        <ErrorState message={progress.error.message} onRetry={() => progress.refetch()} />
      ) : !progress.data.videos.length && !progress.data.activity.some(practised) ? (
        <EmptyState icon={ChartNoAxesColumn} title="Nothing to show yet" description="Take a quiz or create flashcards for one of your videos, and your progress appears here.">
          <Link href="/library" className={buttonVariants()}>Open library</Link>
        </EmptyState>
      ) : (
        <Overview data={progress.data} />
      )}
    </>
  );
}

const practised = (day: ActivityDay) => day.cards + day.questions;

function Stat({ label, value, note }: { label: string; value: string; note: string }) {
  return (
    <div className="rounded-xl border bg-card p-4">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-2xl font-semibold">{value}</dd>
      <dd className="mt-0.5 text-sm text-muted-foreground">{note}</dd>
    </div>
  );
}

function Overview({ data }: { data: Progress }) {
  return (
    <div className="space-y-12">
      <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Streak" value={plural(data.streak_days, "day")} note={data.streak_days ? "in a row" : "Review today to start one"} />
        <Stat label="To review" value={plural(data.cards_due, "card")} note={`of ${data.cards_total}`} />
        <Stat label="Mastered" value={plural(data.cards_mastered, "card")} note={`of ${data.cards_total}`} />
        <Stat label="Average score" value={data.average_percent === null ? "None yet" : `${data.average_percent}%`} note={plural(data.quiz_attempts, "quiz attempt")} />
      </dl>

      <Activity days={data.activity} />

      {data.levels.length > 0 && (
        <section aria-labelledby="levels">
          <h2 id="levels" className="mb-4 text-lg font-semibold">Average score by level</h2>
          <ul className="max-w-xl space-y-3 text-sm">
            {data.levels.map((l) => (
              <li key={l.difficulty} className="grid grid-cols-[4.5rem_1fr_3rem] items-center gap-3">
                <span>{LEVELS[l.difficulty]}</span>
                <span className="h-2 rounded-full bg-muted" aria-hidden="true"><span className="block h-full rounded-full bg-primary" style={{ width: `${l.average_percent}%` }} /></span>
                <span className="text-right font-medium tabular-nums">{l.average_percent}%</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {data.videos.length > 0 && (
        <section aria-labelledby="by-video">
          <h2 id="by-video" className="mb-4 text-lg font-semibold">By video</h2>
          <ul className="divide-y rounded-xl border bg-card">
            {data.videos.map((v) => (
              <li key={v.video_id} className="flex flex-wrap items-center gap-x-4 gap-y-3 px-4 py-4">
                <div className="min-w-0 flex-1 basis-60">
                  <Link href={`/videos/${v.video_id}`} className="block truncate font-medium underline-offset-4 hover:underline">{videoTitle(v)}</Link>
                  <p className="text-sm text-muted-foreground">
                    {[
                      v.cards_total > 0 && `${v.cards_mastered} of ${plural(v.cards_total, "card")} mastered`,
                      v.best_percent !== null && `Best quiz score ${v.best_percent}%`,
                    ].filter(Boolean).join(" · ")}
                  </p>
                </div>
                {v.cards_due > 0 && (
                  <Link href={`/videos/${v.video_id}?tab=cards`} className={buttonVariants({ variant: "outline", size: "sm" })}>
                    Review {plural(v.cards_due, "card")}<span className="sr-only"> from {videoTitle(v)}</span>
                  </Link>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

/** The next round number, so the axis and its midpoint read 4, 10, 20, 40… */
function niceMax(n: number) {
  const size = 10 ** Math.floor(Math.log10(Math.max(n, 1)));
  return Math.max(4, [1, 2, 4, 10].map((m) => m * size).find((m) => m >= n)!);
}

const dayLabel = (date: string, options: Intl.DateTimeFormatOptions) =>
  new Date(`${date}T12:00:00`).toLocaleDateString(undefined, options);

function Activity({ days }: { days: ActivityDay[] }) {
  const top = niceMax(Math.max(...days.map(practised)));
  return (
    <section aria-labelledby="activity-chart">
      <h2 id="activity-chart" className="text-lg font-semibold">Last {days.length} days</h2>
      <p className="mb-4 text-sm text-muted-foreground">Flashcards reviewed and quiz questions answered each day</p>
      <div className="rounded-xl border bg-card p-4 sm:p-5" aria-hidden="true">
        <div className="flex gap-3 text-xs text-muted-foreground tabular-nums">
          <div className="flex h-40 flex-col justify-between text-right leading-none"><span>{top}</span><span>{top / 2}</span><span>0</span></div>
          <div className="relative h-40 flex-1">
            {[0, 50].map((y) => <span key={y} className="absolute inset-x-0 border-t" style={{ top: `${y}%` }} />)}
            <div className="absolute inset-0 flex border-b">
              {days.map((day, i) => (
                <div key={day.date} data-day={day.date} className="group relative flex h-full flex-1 items-end justify-center px-px">
                  {practised(day) > 0 && (
                    <span className="w-full max-w-6 rounded-t-[4px] bg-primary transition-opacity group-hover:opacity-80" style={{ height: `max(3px, ${(100 * practised(day)) / top}%)` }} />
                  )}
                  <span className={cn(
                    "pointer-events-none absolute top-1 z-10 hidden rounded-lg border bg-popover px-3 py-2 text-left whitespace-nowrap text-popover-foreground shadow-md group-hover:block",
                    i < days.length / 2 ? "left-1/2" : "right-1/2",
                  )}>
                    <span className="block text-muted-foreground">{dayLabel(day.date, { weekday: "short", day: "numeric", month: "short" })}</span>
                    <span className="block"><b className="font-semibold">{day.cards}</b> {day.cards === 1 ? "card" : "cards"}</span>
                    <span className="block"><b className="font-semibold">{day.questions}</b> {day.questions === 1 ? "question" : "questions"}</span>
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
        <div className="mt-2 flex justify-between pl-8 text-xs text-muted-foreground">
          <span>{dayLabel(days[0].date, { day: "numeric", month: "short" })}</span><span>Today</span>
        </div>
      </div>
      <details className="mt-3 text-sm">
        <summary className="w-fit cursor-pointer rounded-md font-medium outline-none focus-visible:ring-3 focus-visible:ring-ring/50">Show as a table</summary>
        <table className="mt-3 w-full max-w-md text-left tabular-nums">
          <thead><tr className="border-b text-muted-foreground"><th className="py-2 font-medium">Day</th><th className="py-2 text-right font-medium">Cards</th><th className="py-2 text-right font-medium">Questions</th></tr></thead>
          <tbody>
            {[...days].reverse().map((d) => (
              <tr key={d.date} className="border-b"><td className="py-1.5">{dayLabel(d.date, { day: "numeric", month: "short" })}</td><td className="py-1.5 text-right">{d.cards}</td><td className="py-1.5 text-right">{d.questions}</td></tr>
            ))}
          </tbody>
        </table>
      </details>
    </section>
  );
}
