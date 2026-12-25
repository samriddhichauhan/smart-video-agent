import type { Difficulty, Job, QuizInfo, Video } from "@/lib/types";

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
  writing_notes: "Writing study notes and flashcards",
  succeeded: "Finished",
  failed: "Failed",
};
export const stageLabel = (stage: string) => STAGES[stage] ?? stage;

export const LEVELS: Record<Difficulty, string> = { easy: "Easy", medium: "Medium", hard: "Hard" };

/** Time until a flashcard returns: 10 → "10 min", 4320 → "3 days" */
export function waitLabel(minutes: number): string {
  if (minutes < 60) return `${Math.max(1, Math.round(minutes))} min`;
  if (minutes < 1440) return plural(Math.round(minutes / 60), "hour");
  return plural(Math.round(minutes / 1440), "day");
}

/** "hi" → "Hindi" */
export function languageName(code: string): string {
  try {
    return new Intl.DisplayNames(["en"], { type: "language" }).of(code) ?? code;
  } catch {
    return code;
  }
}

export const MIN_WORDS = 50;
export const MAX_WORDS = 2000;
/** A summary length someone typed, or null if the API wouldn't accept it. */
export function wordCount(text: string): number | null {
  const n = /^\s*\d+\s*$/.test(text) ? Number(text) : NaN;
  return n >= MIN_WORDS && n <= MAX_WORDS ? n : null;
}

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
