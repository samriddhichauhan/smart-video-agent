"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, CircleAlert, LoaderCircle } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Thumbnail } from "@/components/app/thumbnail";
import { ErrorState, InlineError, PageHeader } from "@/components/states";
import { Button, buttonVariants } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { isActive, stageLabel } from "@/lib/format";
import { useJob } from "@/lib/queries";
import type { Job, JobAccepted, JobInput } from "@/lib/types";
import { cn } from "@/lib/utils";
import { youtubeId } from "@/lib/youtube";

function useSubmit() {
  const router = useRouter();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ url, translate = false, summarize = false, quiz = false, study_guide = false }: JobInput) =>
      api.post<JobAccepted>("/videos", { url, translate, summarize, quiz, study_guide }),
    onSuccess: (job) => {
      client.invalidateQueries({ queryKey: ["jobs"] });
      router.push(`/submit?job=${job.job_id}`); // in the URL, so a reload keeps the progress view
    },
  });
}

export function SubmitVideo({ initialUrl = "", jobId }: { initialUrl?: string; jobId?: string }) {
  return (
    <div className="max-w-2xl">
      {jobId ? <JobProgress key={jobId} id={jobId} /> : <SubmitForm initialUrl={initialUrl} />}
    </div>
  );
}

function SubmitForm({ initialUrl }: { initialUrl: string }) {
  const [url, setUrl] = useState(initialUrl);
  const [touched, setTouched] = useState(false);
  const [translate, setTranslate] = useState(false);
  const [summarize, setSummarize] = useState(true);
  const [quiz, setQuiz] = useState(true);
  const [studyGuide, setStudyGuide] = useState(false);
  const submit = useSubmit();
  const id = youtubeId(url);
  const error = touched && !id
    ? url.trim() ? "That isn’t a link to a YouTube video. Playlists and channels won’t work." : "Paste a YouTube link first."
    : submit.error?.message;

  return (
    <>
      <PageHeader title="New video" description="Works with public YouTube videos. Longer videos take longer to transcribe." />
      <form
        noValidate
        className="space-y-8"
        onSubmit={(event) => {
          event.preventDefault();
          setTouched(true);
          if (id) submit.mutate({ url: url.trim(), translate, summarize, quiz, study_guide: studyGuide });
        }}
      >
        <div className="space-y-2">
          <Label htmlFor="url">YouTube link</Label>
          <Input
            id="url" type="url" inputMode="url" placeholder="https://www.youtube.com/watch?v=…" className="h-11 bg-card"
            value={url} onChange={(e) => { setUrl(e.target.value); submit.reset(); }} onBlur={() => url && setTouched(true)}
            aria-invalid={!!error} aria-describedby={error ? "url-error" : undefined}
          />
          {error && <InlineError id="url-error">{error}</InlineError>}
          {id && <Thumbnail youtubeId={id} className="mt-4 max-w-64" />}
        </div>

        <fieldset>
          <legend className="mb-3 text-sm font-medium">Transcript language</legend>
          <div className="grid gap-3 sm:grid-cols-2">
            {([[false, "Original", "Keep the language spoken in the video."], [true, "English", "Translate other languages, such as Hindi."]] as const).map(
              ([value, label, hint]) => (
                <label key={label} className="flex cursor-pointer gap-3 rounded-xl border bg-card p-4 has-checked:border-primary has-focus-visible:ring-3 has-focus-visible:ring-ring/50">
                  <input type="radio" name="language" checked={translate === value} onChange={() => setTranslate(value)} className="mt-1 size-4 accent-primary outline-none" />
                  <span><span className="block text-sm font-medium">{label}</span><span className="text-sm text-muted-foreground">{hint}</span></span>
                </label>
              ),
            )}
          </div>
        </fieldset>

        <fieldset>
          <legend className="mb-3 text-sm font-medium">Also create</legend>
          <div className="space-y-3">
            <Label className="flex items-center gap-3 font-normal"><Checkbox checked={summarize} onCheckedChange={setSummarize} /> AI summary</Label>
            <Label className="flex items-center gap-3 font-normal"><Checkbox checked={quiz} onCheckedChange={setQuiz} /> Multiple-choice quiz</Label>
            <Label className="flex items-center gap-3 font-normal"><Checkbox checked={studyGuide} onCheckedChange={setStudyGuide} /> Study notes and flashcards</Label>
          </div>
        </fieldset>

        <Button type="submit" size="lg" disabled={submit.isPending}>{submit.isPending ? "Submitting…" : "Process video"}</Button>
      </form>
    </>
  );
}

function jobSteps(job: Job): string[] {
  const translate = job.input.translate || job.type === "translation";
  return [
    "downloading",
    translate ? "translating" : "transcribing",
    ...(job.input.summarize ? ["summarizing"] : []),
    ...(job.input.quiz ? ["generating_quiz"] : []),
    ...(job.input.study_guide ? ["writing_notes"] : []),
  ];
}

/** Index of the step in progress. A failed job reports only "failed", so use what it saved. */
function currentStep(job: Job, steps: string[]): number {
  if (job.status === "succeeded") return steps.length;
  if (job.status !== "failed") return steps.indexOf(job.stage);
  if (!job.transcript_id) return -1; // download or transcription; the API doesn't say which
  const failed = job.input.summarize && !job.summary_id ? "summarizing" : job.input.quiz && !job.quiz_id ? "generating_quiz" : "writing_notes";
  return steps.indexOf(failed);
}

function JobProgress({ id }: { id: string }) {
  const { data: job, error, isPending, refetch } = useJob(id);
  const submit = useSubmit();

  if (isPending) {
    return <div className="space-y-4" role="status" aria-label="Loading progress"><Skeleton className="h-9 w-64" /><Skeleton className="h-48" /></div>;
  }
  if (!job) return <ErrorState message={error?.message ?? "Unknown error"} onRetry={() => refetch()} />;

  const steps = jobSteps(job);
  const current = currentStep(job, steps);
  const failed = job.status === "failed";
  const active = isActive(job);
  const title = active ? "Processing your video" : !failed ? "Your video is ready" : job.video_id ? "Only part of this finished" : "This video couldn’t be processed";

  return (
    <>
      <PageHeader title={title} description={active ? "You can leave this page. Processing continues, and the dashboard shows progress." : undefined} />
      <div className="flex flex-col gap-6 rounded-xl border bg-card p-5 sm:flex-row">
        {job.input.video_id && <Thumbnail youtubeId={job.input.video_id} className="w-full shrink-0 self-start sm:w-48" />}
        <ol className="flex-1 space-y-3 text-sm">
          {steps.map((step, i) => {
            const state = i < current ? "done" : i === current ? (failed ? "failed" : "current") : "waiting";
            return (
              <li key={step} aria-current={state === "current" ? "step" : undefined} className={cn("flex items-center gap-3", state === "waiting" && "text-muted-foreground")}>
                <span className="grid size-5 place-items-center" aria-hidden="true">
                  {state === "done" ? <Check className="size-4 text-success" />
                    : state === "current" ? <LoaderCircle className="size-4 animate-spin" />
                    : state === "failed" ? <CircleAlert className="size-4 text-destructive" />
                    : <span className="size-1.5 rounded-full bg-current opacity-50" />}
                </span>
                {stageLabel(step)}
                <span className="sr-only">({state})</span>
              </li>
            );
          })}
        </ol>
      </div>
      <p className="sr-only" role="status">{stageLabel(job.stage)}</p>

      {failed && (
        <div className="mt-5 space-y-2">
          <InlineError>{job.error?.message ?? "Something went wrong."}</InlineError>
          {job.video_id && <p className="text-sm text-muted-foreground">The transcript was saved. You can create the missing parts from the study page.</p>}
          {submit.error && <InlineError>{submit.error.message}</InlineError>}
        </div>
      )}
      <div className="mt-6 flex flex-wrap gap-2">
        {job.video_id && !active && <Link href={`/videos/${job.video_id}`} className={buttonVariants({ size: "lg" })}>Open study page</Link>}
        {failed && !job.video_id && job.input.url && (
          <Button size="lg" disabled={submit.isPending} onClick={() => submit.mutate(job.input)}>Try again</Button>
        )}
        <Link href="/submit" className={buttonVariants({ variant: "outline", size: "lg" })}>Add another video</Link>
      </div>
    </>
  );
}
