import type { Job, QuizInfo, Video } from "@/lib/types";

const pad = (n: number, width = 2) => String(n).padStart(width, "0");

/** 75 → "1:15", 3675 → "1:01:15" */
export function timecode(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${m}:${pad(s % 60)}`;
}

/** Subtitle timestamp: 00:01:15,250 (SRT) or 00:01:15.250 (VTT) */
export function subtitleTime(seconds: number, separator: "," | "."): string {
  const ms = Math.max(0, Math.round(seconds * 1000));
  const s = Math.floor(ms / 1000);
  return `${pad(Math.floor(s / 3600))}:${pad(Math.floor((s % 3600) / 60))}:${pad(s % 60)}${separator}${pad(ms % 1000, 3)}`;
}

export function shortDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export function plural(n: number, word: string, many = `${word}s`): string {
  return `${n.toLocaleString()} ${n === 1 ? word : many}`;
}

export const videoTitle = (video?: Pick<Video, "title"> | null) => video?.title || "Untitled video";

export const quizTitle = (quiz: QuizInfo, videos?: Video[]) =>
  quiz.title || videos?.find((v) => v.id === quiz.video_id)?.title || "Untitled quiz";

export const isActive = (job?: Job | null) => job?.status === "queued" || job?.status === "running";

const STAGES: Record<string, string> = {
  queued: "Waiting to start",
  running: "Starting",
  downloading: "Downloading audio",
  transcribing: "Transcribing speech",
  translating: "Translating to English",
  summarizing: "Writing the summary",
  generating_quiz: "Writing quiz questions",
  succeeded: "Finished",
  failed: "Failed",
};
export const stageLabel = (stage: string) => STAGES[stage] ?? stage;

/** Where to go after login. Only same-site paths, so links can't send people elsewhere. */
export function safeNext(next: string | null | undefined): string {
  if (!next?.startsWith("/")) return "/dashboard";
  try {
    const url = new URL(next, "http://site.invalid");
    return url.origin === "http://site.invalid" ? url.pathname + url.search : "/dashboard";
  } catch {
    return "/dashboard";
  }
}
