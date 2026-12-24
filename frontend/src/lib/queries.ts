import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { isActive } from "@/lib/format";
import type {
  Attempt, Job, JobAccepted, Page, Quiz, QuizInfo, SavedVideo, Summary, Transcript, User, Video, VideoDetail,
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
    for (const key of ["videos", "video", "summaries", "quizzes", "jobs"]) {
      client.invalidateQueries({ queryKey: [key] });
    }
  }, [ended, client]);
  return query;
}

/** Create a summary or quiz for a transcript, including one already running after a reload. */
export function useGenerate(kind: "summary" | "quiz", videoId: string, transcriptId?: string) {
  const client = useQueryClient();
  const [startedId, setStartedId] = useState<string | null>(null);
  const jobs = useJobs();
  const running = jobs.data?.items.find(
    (job) =>
      isActive(job) &&
      ((job.type === kind && job.input.transcript_id === transcriptId) ||
        (job.type === "video" && job.video_id === videoId &&
          (kind === "summary" ? job.input.summarize && !job.summary_id : job.input.quiz && !job.quiz_id))),
  );
  const job = useJob(startedId ?? running?.job_id);
  const start = useMutation({
    mutationFn: () =>
      api.post<JobAccepted>(kind === "summary" ? "/summaries" : "/quizzes", { transcript_id: transcriptId }),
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
      for (const key of ["videos", "saved", "summaries", "quizzes", "jobs", "chat-sessions"]) {
        client.invalidateQueries({ queryKey: [key] });
      }
    },
    onError: (error) => toast.error(error.message),
  });
}
