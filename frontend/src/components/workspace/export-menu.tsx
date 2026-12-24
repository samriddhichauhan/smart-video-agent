"use client";

import { Download } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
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

export function ExportMenu({ title, transcript, summary, quiz }: {
  title: string; transcript?: Transcript; summary?: Summary; quiz?: Quiz;
}) {
  const timed = !!transcript?.segments.length;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger render={<Button variant="outline" />}><Download /> Export</DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-64">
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
