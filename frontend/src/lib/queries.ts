import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { isActive } from "@/lib/format";
import type {
  Attempt, Flashcard, Job, JobAccepted, JobInput, Page, Progress, Quiz, QuizInfo, Rating, SavedVideo, StudyGuide, Summary,
  Transcript, User, Video, VideoDetail,
} from "@/lib/types";

const POLL_MS = 2000;

export const useMe = () => useQuery({ queryKey: ["me"], queryFn: () => api.get<User>("/auth/me") });

export const useVideos = () => useQuery({ queryKey: ["videos"], queryFn: () => api.all<Video>("/library/videos") });
export const useVideo = (id: string) =>
  useQuery({ queryKey: ["video", id], queryFn: () => api.get<VideoDetail>(`/library/videos/${id}`) });
export const useTranscript = (id?: string) =>
  useQuery({
    queryKey: ["transcript", id],
    queryFn: () => api.get<Transcript>(`/library/transcripts/${id}`),
    enabled: !!id,
    staleTime: Infinity, // transcripts never change once stored
  });
export const useSummaries = () =>
  useQuery({ queryKey: ["summaries"], queryFn: () => api.all<Summary>("/library/summaries") });
export const useQuizzes = () =>
  useQuery({ queryKey: ["quizzes"], queryFn: () => api.all<QuizInfo>("/library/quizzes") });
export const useQuiz = (id?: string) =>
  useQuery({
    queryKey: ["quiz", id],
    queryFn: () => api.get<Quiz>(`/library/quizzes/${id}`),
    enabled: !!id,
    staleTime: Infinity,
  });
export const useAttempts = (quizId: string) =>
  useQuery({
    queryKey: ["attempts", quizId],
    queryFn: () => api.get<Attempt[]>(`/library/quizzes/${quizId}/attempts`),
  });

/** Recent jobs; polls only while something is in progress. */
export const useJobs = () =>
  useQuery({
    queryKey: ["jobs"],
    queryFn: () => api.get<Page<Job>>("/jobs?limit=20"),
    refetchInterval: (query) => (query.state.data?.items.some(isActive) ? POLL_MS : false),
  });

/** One job, polled until it ends. Library data is refreshed when it does. */
export function useJob(id?: string | null) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["job", id],
    queryFn: () => api.get<Job>(`/jobs/${id}`),
    enabled: !!id,
    refetchInterval: (q) => (q.state.data && !isActive(q.state.data) ? false : POLL_MS),
  });
  const ended = !!query.data && !isActive(query.data);
  useEffect(() => {
    if (!ended) return;
    for (const key of ["videos", "video", "summaries", "quizzes", "study-guides", "progress", "jobs"]) {
      client.invalidateQueries({ queryKey: [key] });
    }
  }, [ended, client]);
  return query;
}

type GenerateKind = "summary" | "quiz" | "study_guide";
type GenerateOptions = Pick<JobInput, "target_words" | "difficulty">;
const GENERATE_PATH: Record<GenerateKind, string> = { summary: "/summaries", quiz: "/quizzes", study_guide: "/study-guides" };

/** Whether a job is already making this, including jobs started before a reload. */
export function isMaking(job: Job, kind: GenerateKind, videoId: string, transcriptId: string | undefined, options: GenerateOptions) {
  if (!isActive(job)) return false;
  if (job.type === kind) {
    return job.input.transcript_id === transcriptId && job.input.target_words === options.target_words &&
      job.input.difficulty === options.difficulty;
  }
  if (job.type !== "video" || job.video_id !== videoId) return false;
  // Processing a new video makes the standard summary and a medium quiz.
  if (kind === "summary") return !!job.input.summarize && !job.summary_id && !options.target_words;
  if (kind === "quiz") return !!job.input.quiz && !job.quiz_id && options.difficulty === "medium";
  return !!job.input.study_guide && !job.study_guide_id;
}

/** Create study material for a transcript. The API returns a stored result when it has one, unless `refresh` is set. */
export function useGenerate(kind: GenerateKind, videoId: string, transcriptId?: string, options: GenerateOptions = {}) {
  const client = useQueryClient();
  const key = JSON.stringify([transcriptId, options]);
  // What was started last. It only counts while the same options are chosen.
  const [started, setStarted] = useState<{ key: string; jobId?: string } | null>(null);
  const mine = started?.key === key;
  const jobs = useJobs();
  const running = jobs.data?.items.find((job) => isMaking(job, kind, videoId, transcriptId, options));
  const jobId = (mine ? started.jobId : undefined) ?? running?.job_id;
  const job = useJob(jobId);
  const start = useMutation({
    mutationFn: (refresh: boolean) =>
      api.post<JobAccepted>(GENERATE_PATH[kind], { transcript_id: transcriptId, ...options, refresh }),
    onMutate: () => setStarted({ key }),
    onSuccess: (accepted) => {
      setStarted({ key, jobId: accepted.job_id });
      client.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
  return {
    start: (refresh = false) => start.mutate(refresh),
    busy: (mine && start.isPending) || (!!jobId && job.isPending) || isActive(job.data),
    stage: job.data?.stage ?? "queued",
    error: (mine ? start.error?.message : undefined) ?? (job.data?.status === "failed" ? job.data.error?.message : undefined),
  };
}

/** Translate a video's speech to English. The result is another transcript of the same video. */
export function useTranslate(video?: VideoDetail) {
  const client = useQueryClient();
  const [startedId, setStartedId] = useState<string | null>(null);
  const jobs = useJobs();
  const running = jobs.data?.items.find(
    (job) => isActive(job) && job.type === "translation" && job.input.video_id === video?.youtube_video_id);
  const job = useJob(startedId ?? running?.job_id);
  const start = useMutation({
    mutationFn: () => api.post<JobAccepted>("/translations", { url: video!.url }),
    onSuccess: (accepted) => {
      setStartedId(accepted.job_id);
      client.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
  return {
    start: () => start.mutate(),
    busy: start.isPending || (!!startedId && job.isPending) || isActive(job.data),
    stage: job.data?.stage ?? "queued",
    error: start.error?.message ?? (job.data?.status === "failed" ? job.data.error?.message : undefined),
  };
}

/** One study guide per transcript, newest first. */
export const useStudyGuides = (videoId: string) =>
  useQuery({
    queryKey: ["study-guides", videoId],
    queryFn: () => api.get<StudyGuide[]>(`/library/videos/${videoId}/study-guides`),
  });

export function useReviewCard(videoId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, rating }: { id: string; rating: Rating }) =>
      api.post<Flashcard>(`/library/flashcards/${id}/reviews`, { rating }),
    onSuccess: (card) => {
      client.setQueryData<StudyGuide[]>(["study-guides", videoId], (guides) =>
        guides?.map((g) => ({ ...g, flashcards: g.flashcards.map((c) => (c.id === card.id ? card : c)) })));
      client.invalidateQueries({ queryKey: ["progress"] });
    },
  });
}

export const useProgress = () =>
  useQuery({
    queryKey: ["progress"],
    queryFn: () => api.get<Progress>(`/library/progress?utc_offset_minutes=${-new Date().getTimezoneOffset()}`),
  });

export const useSaved = () =>
  useQuery({ queryKey: ["saved"], queryFn: () => api.all<SavedVideo>("/library/saved-videos") });

export function useToggleSaved(videoId: string) {
  const client = useQueryClient();
  const { data, isPending } = useSaved();
  const saved = data?.find((s) => s.video_id === videoId);
  const toggle = useMutation({
    mutationFn: async () => {
      if (saved) await api.delete(`/library/saved-videos/${saved.id}`);
      else await api.post("/library/saved-videos", { video_id: videoId });
    },
    onSuccess: () => toast.success(saved ? "Removed from saved" : "Saved to your library"),
    onError: (error) => toast.error(error.message),
    onSettled: () => client.invalidateQueries({ queryKey: ["saved"] }),
  });
  return { saved: !!saved, toggle: () => toggle.mutate(), busy: isPending || toggle.isPending };
}

export function useDeleteVideo() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.delete(`/library/videos/${id}`),
    onSuccess: () => {
      toast.success("Video deleted");
      for (const key of ["videos", "saved", "summaries", "quizzes", "progress", "jobs", "chat-sessions"]) {
        client.invalidateQueries({ queryKey: [key] });
      }
    },
    onError: (error) => toast.error(error.message),
  });
}
