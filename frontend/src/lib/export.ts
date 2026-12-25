import { subtitleTime, timecode } from "@/lib/format";
import type { Quiz, Segment, Transcript } from "@/lib/types";

const oneLine = (text: string) => text.replace(/\s+/g, " ").trim();

export function transcriptText(t: Pick<Transcript, "text" | "segments">): string {
  if (!t.segments.length) return t.text;
  return t.segments.map((s) => `[${timecode(s.start_seconds)}] ${oneLine(s.text)}`).join("\n") + "\n";
}

export function toSrt(segments: Segment[]): string {
  return segments
    .map((s, i) =>
      `${i + 1}\n${subtitleTime(s.start_seconds, ",")} --> ${subtitleTime(s.end_seconds, ",")}\n${oneLine(s.text)}\n`)
    .join("\n");
}

export function toVtt(segments: Segment[]): string {
  const escape = (text: string) => text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const cues = segments.map((s) =>
    `${subtitleTime(s.start_seconds, ".")} --> ${subtitleTime(s.end_seconds, ".")}\n${escape(oneLine(s.text))}\n`);
  return `WEBVTT\n\n${cues.join("\n")}`;
}

export function quizText(quiz: Pick<Quiz, "questions">): string {
  return quiz.questions
    .map((q, i) => `${i + 1}. ${q.prompt}\n${q.options.map((o, j) => `   ${"ABCDEFGHIJ"[j]}) ${o}`).join("\n")}\n`)
    .join("\n");
}

export function fileName(title: string, suffix: string): string {
  const base = title.replace(/[\\/:*?"<>|\u0000-\u001f]/g, "").replace(/\s+/g, "-").slice(0, 80).replace(/^[.-]+|[.-]+$/g, "");
  return `${base || "video"}-${suffix}`;
}

export function download(name: string, content: string | Blob, type = "text/plain") {
  const url = URL.createObjectURL(typeof content === "string" ? new Blob([content], { type: `${type};charset=utf-8` }) : content);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
