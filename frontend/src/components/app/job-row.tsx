import { CircleAlert, CircleCheck, LoaderCircle } from "lucide-react";
import Link from "next/link";
import { isActive, shortDate, stageLabel } from "@/lib/format";
import type { Job, JobType, Video } from "@/lib/types";

const KIND: Record<JobType, string> = {
  video: "Video", transcription: "Transcript", translation: "Translation", summary: "Summary", quiz: "Quiz",
  study_guide: "Study notes",
};

export function JobRow({ job, videos }: { job: Job; videos?: Video[] }) {
  const title = videos?.find((v) => v.id === job.video_id)?.title ?? job.input.url ?? "Deleted video";
  // Processing jobs have a progress page; the others show progress in the workspace.
  const href = job.input.url && job.status !== "succeeded" ? `/submit?job=${job.job_id}` : job.video_id ? `/videos/${job.video_id}` : null;
  const body = (
    <>
      {isActive(job) ? (
        <LoaderCircle className="size-4 shrink-0 animate-spin text-muted-foreground" aria-hidden="true" />
      ) : job.status === "failed" ? (
        <CircleAlert className="size-4 shrink-0 text-destructive" aria-hidden="true" />
      ) : (
        <CircleCheck className="size-4 shrink-0 text-success" aria-hidden="true" />
      )}
      <span className="min-w-0 flex-1">
        <span className="block truncate font-medium">{title}</span>
        <span className="block truncate text-muted-foreground">
          {KIND[job.type]} · {job.status === "failed" ? `Failed: ${job.error?.message ?? "unknown error"}` : stageLabel(job.stage)}
        </span>
      </span>
      <span className="shrink-0 text-muted-foreground max-sm:hidden">{shortDate(job.created_at)}</span>
    </>
  );
  const row = "flex items-center gap-3 px-4 py-3 text-sm";
  return (
    <li>
      {href ? (
        <Link href={href} className={`${row} rounded-xl outline-none hover:bg-accent/60 focus-visible:ring-3 focus-visible:ring-ring/50`}>{body}</Link>
      ) : (
        <div className={row}>{body}</div>
      )}
    </li>
  );
}
