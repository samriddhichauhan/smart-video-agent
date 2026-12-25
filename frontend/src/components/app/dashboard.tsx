"use client";

import { ArrowRight, Clapperboard } from "lucide-react";
import Link from "next/link";
import { JobRow } from "@/components/app/job-row";
import { VideoCard, videoGrid, VideoGridSkeleton } from "@/components/app/video-card";
import { EmptyState, ErrorState, PageHeader } from "@/components/states";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { plural } from "@/lib/format";
import { useJobs, useMe, useProgress, useVideos } from "@/lib/queries";

export function Dashboard() {
  const me = useMe();
  const videos = useVideos();
  const jobs = useJobs();
  const due = useProgress().data?.cards_due; // an extra: if it fails to load, the page is fine without it
  const name = me.data?.display_name;

  return (
    <>
      <PageHeader title={name ? `Welcome back, ${name}` : "Dashboard"} description="Add a video, or keep going with a recent one." />

      <form action="/submit" className="flex max-w-2xl flex-col gap-2 sm:flex-row">
        <label htmlFor="quick-url" className="sr-only">YouTube link</label>
        <Input id="quick-url" name="url" type="url" required placeholder="Paste a YouTube link" className="h-11 bg-card" />
        <Button type="submit" size="lg">Continue <ArrowRight /></Button>
      </form>

      {!!due && (
        <p className="mt-6 text-sm">
          <Link href="/progress" className="font-medium underline underline-offset-4">{plural(due, "flashcard")} to review</Link>
        </p>
      )}

      <section aria-labelledby="recent-videos" className="mt-12">
        <div className="mb-4 flex items-center justify-between">
          <h2 id="recent-videos" className="text-lg font-semibold">Recent videos</h2>
          {!!videos.data?.length && (
            <Link href="/library" className="text-sm font-medium underline underline-offset-4">View library</Link>
          )}
        </div>
        {videos.isPending ? (
          <VideoGridSkeleton />
        ) : videos.isError ? (
          <ErrorState message={videos.error.message} onRetry={() => videos.refetch()} />
        ) : videos.data.length === 0 ? (
          <EmptyState icon={Clapperboard} title="No videos yet" description="Videos you process appear here, with their transcript, summary and quiz.">
            <Link href="/submit" className={buttonVariants()}>Add your first video</Link>
          </EmptyState>
        ) : (
          <div className={videoGrid}>{videos.data.slice(0, 3).map((v) => <VideoCard key={v.id} video={v} />)}</div>
        )}
      </section>

      {(jobs.isPending || jobs.isError || jobs.data.items.length > 0) && (
        <section aria-labelledby="activity" className="mt-12">
          <h2 id="activity" className="mb-4 text-lg font-semibold">Activity</h2>
          {jobs.isPending ? (
            <div className="space-y-3" role="status" aria-label="Loading activity">
              <Skeleton className="h-14" /><Skeleton className="h-14" />
            </div>
          ) : jobs.isError ? (
            <ErrorState message={jobs.error.message} onRetry={() => jobs.refetch()} />
          ) : (
            <ul className="divide-y rounded-xl border bg-card">
              {jobs.data.items.slice(0, 5).map((job) => <JobRow key={job.job_id} job={job} videos={videos.data} />)}
            </ul>
          )}
        </section>
      )}
    </>
  );
}
