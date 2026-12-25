"use client";

import { Download } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { api } from "@/lib/api";
import { download, fileName, quizText, toSrt, toVtt, transcriptText } from "@/lib/export";
import type { Quiz, Summary, Transcript } from "@/lib/types";

async function copy(text: string, what: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast.success(`${what} copied`);
  } catch {
    toast.error("Your browser blocked copying. Download the file instead.");
  }
}

export function ExportMenu({ videoId, title, transcript, summary, quiz, hasGuide }: {
  videoId: string; title: string; hasGuide: boolean; transcript?: Transcript; summary?: Summary; quiz?: Quiz;
}) {
  const timed = !!transcript?.segments.length;
  const [exporting, setExporting] = useState(false);
  const canExport = !exporting && (!!summary || hasGuide || !!quiz?.questions.length);
  async function studyPack(format: "pdf" | "docx") {
    // Exactly what's on screen: this transcript, summary length and quiz level.
    const query = new URLSearchParams({ format });
    if (transcript) query.set("transcript_id", transcript.id);
    if (summary) query.set("summary_id", summary.id);
    if (quiz) query.set("quiz_id", quiz.id);
    setExporting(true);
    const progress = toast.loading("Preparing your file…");
    try {
      download(fileName(title, `study-pack.${format}`), await api.file(`/library/videos/${videoId}/export?${query}`));
      toast.success("Study pack downloaded", { id: progress });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The export failed.", { id: progress });
    } finally {
      setExporting(false);
    }
  }
  return (
    <DropdownMenu>
      <DropdownMenuTrigger render={<Button variant="outline" />}><Download /> Export</DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-64">
        <DropdownMenuGroup>
          <DropdownMenuLabel>Study pack: summary, notes, cards and quiz</DropdownMenuLabel>
          <DropdownMenuItem disabled={!canExport} onClick={() => studyPack("pdf")}>PDF (.pdf)</DropdownMenuItem>
          <DropdownMenuItem disabled={!canExport} onClick={() => studyPack("docx")}>Word (.docx)</DropdownMenuItem>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuLabel>Transcript</DropdownMenuLabel>
          <DropdownMenuItem disabled={!transcript} onClick={() => copy(transcriptText(transcript!), "Transcript")}>Copy</DropdownMenuItem>
          <DropdownMenuItem disabled={!transcript} onClick={() => download(fileName(title, "transcript.txt"), transcriptText(transcript!))}>Text (.txt)</DropdownMenuItem>
          <DropdownMenuItem disabled={!timed} onClick={() => download(fileName(title, "subtitles.srt"), toSrt(transcript!.segments))}>Subtitles (.srt)</DropdownMenuItem>
          <DropdownMenuItem disabled={!timed} onClick={() => download(fileName(title, "subtitles.vtt"), toVtt(transcript!.segments), "text/vtt")}>Web subtitles (.vtt)</DropdownMenuItem>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuLabel>Summary</DropdownMenuLabel>
          <DropdownMenuItem disabled={!summary} onClick={() => copy(summary!.content, "Summary")}>Copy</DropdownMenuItem>
          <DropdownMenuItem disabled={!summary} onClick={() => download(fileName(title, "summary.md"), summary!.content, "text/markdown")}>Markdown (.md)</DropdownMenuItem>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuLabel>Quiz</DropdownMenuLabel>
          <DropdownMenuItem disabled={!quiz?.questions.length} onClick={() => download(fileName(title, "quiz.txt"), quizText(quiz!))}>Questions only (.txt)</DropdownMenuItem>
          <DropdownMenuItem disabled={!quiz} onClick={() => download(fileName(title, "quiz-answers.txt"), quiz!.raw_text)}>With answers (.txt)</DropdownMenuItem>
        </DropdownMenuGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
