"use client";

import { Languages } from "lucide-react";
import { useCallback, useRef, useState } from "react";
import { SaveButton } from "@/components/app/video-card";
import { QuizPanel } from "@/components/quiz/quiz-panel";
import { ErrorState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { CardsPanel } from "@/components/workspace/cards-panel";
import { ChatPanel } from "@/components/workspace/chat-panel";
import { ExportMenu } from "@/components/workspace/export-menu";
import { GenerateStatus } from "@/components/workspace/generate";
import { NotesPanel } from "@/components/workspace/notes-panel";
import { Player, type PlayerHandle } from "@/components/workspace/player";
import { SummaryPanel } from "@/components/workspace/summary-panel";
import { TranscriptPanel } from "@/components/workspace/transcript-panel";
import { languageName, shortDate, timecode, videoTitle } from "@/lib/format";
import { useQuiz, useQuizzes, useStudyGuides, useSummaries, useTranscript, useTranslate, useVideo } from "@/lib/queries";
import { segmentAt } from "@/lib/search";
import type { Difficulty, Segment, TranscriptInfo } from "@/lib/types";

const transcriptLabel = (t: TranscriptInfo) =>
  `${t.is_translation ? "English translation" : `Original${t.language ? ` (${languageName(t.language)})` : ""}`}, ${shortDate(t.created_at)}`;

const TABS = { transcript: "Transcript", summary: "Summary", notes: "Notes", cards: "Cards", quiz: "Quiz", chat: "Chat" };

export function Workspace({ id, initialTab }: { id: string; initialTab?: string }) {
  const video = useVideo(id);
  const [chosenId, setChosenId] = useState<string>();
  const transcripts = video.data?.transcripts ?? [];
  const transcriptId = chosenId ?? transcripts.at(-1)?.id; // the API lists oldest first
  const transcript = useTranscript(transcriptId);
  const summaries = useSummaries();
  const quizzes = useQuizzes();

  // Lists are newest first. Prefer results made from the transcript on screen.
  const ofVideo = summaries.data?.filter((s) => s.video_id === id);
  const newestSummary = ofVideo?.find((s) => s.transcript_id === transcriptId) ?? ofVideo?.[0];
  const [chosenWords, setChosenWords] = useState<number | null>(); // undefined until a length is picked
  const words = chosenWords === undefined ? newestSummary?.target_words ?? null : chosenWords;
  const summary = chosenWords === undefined ? newestSummary : ofVideo?.find((s) => s.transcript_id === transcriptId && s.target_words === words);

  const quizzesOfVideo = quizzes.data?.filter((q) => q.video_id === id);
  const [chosenLevel, setChosenLevel] = useState<Difficulty>();
  const quizInfo = chosenLevel ? quizzesOfVideo?.find((q) => q.difficulty === chosenLevel) : quizzesOfVideo?.[0];
  const quizId = quizInfo?.id;
  const quiz = useQuiz(quizId);
  const level = chosenLevel ?? (quizInfo ? quizInfo.difficulty : "medium");

  const guides = useStudyGuides(id);
  const guide = guides.data?.find((g) => g.transcript_id === transcriptId);
  const translation = useTranslate(video.data);
  const original = transcripts.find((t) => !t.is_translation);
  const canTranslate = !!original?.language && original.language !== "en" && !transcripts.some((t) => t.is_translation);

  const player = useRef<PlayerHandle>(null);
  const [activePosition, setActivePosition] = useState(-1);
  const segments = transcript.data?.segments;
  const seek = useCallback((segment: Segment) => {
    player.current?.seek(segment.start_seconds);
    setActivePosition(segment.position);
  }, []);
  const seekTo = (seconds: number) => {
    player.current?.seek(seconds);
    if (segments) setActivePosition(segments[segmentAt(segments, seconds)]?.position ?? -1);
  };
  // Runs several times a second; React skips the render while the line is unchanged.
  const onTime = (seconds: number) => {
    if (seconds > 0 && segments) setActivePosition(segments[segmentAt(segments, seconds)]?.position ?? -1);
  };

  if (video.isPending) {
    return (
      <div role="status" aria-label="Loading video">
        <Skeleton className="mb-6 h-9 w-2/3" />
        <div className="grid gap-8 lg:grid-cols-[1.25fr_1fr]"><Skeleton className="aspect-video" /><Skeleton className="h-96" /></div>
      </div>
    );
  }
  if (video.isError) {
    return <ErrorState title="This video isn’t available" message={video.error.message} onRetry={() => video.refetch()} />;
  }

  const title = videoTitle(video.data);
  const meta = [video.data.channel, video.data.duration_seconds != null && timecode(video.data.duration_seconds)].filter(Boolean).join(" · ");

  return (
    <div>
      <header className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 max-w-3xl">
          <h1 className="text-2xl font-semibold sm:text-3xl">{title}</h1>
          {meta && <p className="mt-1.5 text-muted-foreground">{meta}</p>}
        </div>
        <div className="flex gap-2">
          <SaveButton videoId={id} title={title} withLabel />
          <ExportMenu videoId={id} title={title} transcript={transcript.data} summary={summary} quiz={quiz.data} hasGuide={!!guide} />
        </div>
      </header>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)] lg:gap-10">
        <div className="z-20 -mx-4 self-start bg-background max-lg:sticky max-lg:top-14 sm:mx-0 lg:sticky lg:top-10 max-sm:[&>div]:rounded-none">
          <Player ref={player} youtubeId={video.data.youtube_video_id} title={title} onTime={onTime} />
        </div>

        <Tabs defaultValue={initialTab && initialTab in TABS ? initialTab : "transcript"} className="min-w-0 gap-5">
          <TabsList className="w-full justify-start overflow-x-auto">
            {Object.entries(TABS).map(([value, label]) => <TabsTrigger key={value} value={value} className="flex-auto px-1.5 sm:px-3 lg:px-1.5 2xl:px-3">{label}</TabsTrigger>)}
          </TabsList>
          <TabsContent value="transcript" className="text-base">
            {transcripts.length > 1 && (
              <label className="mb-4 flex items-center gap-3 text-sm">
                <span className="shrink-0 text-muted-foreground">Version</span>
                <select
                  className="h-10 min-w-0 flex-1 rounded-lg border border-input bg-card px-3 outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
                  value={transcriptId}
                  onChange={(e) => { setChosenId(e.target.value); setActivePosition(-1); }}
                >
                  {transcripts.map((t) => <option key={t.id} value={t.id}>{transcriptLabel(t)}</option>)}
                </select>
              </label>
            )}
            {canTranslate && (
              <div className="mb-4 flex flex-wrap items-center gap-3">
                {!translation.busy && <Button variant="outline" size="sm" onClick={translation.start}><Languages /> Translate {languageName(original!.language!)} to English</Button>}
                <GenerateStatus generation={translation} />
              </div>
            )}
            <TranscriptPanel
              transcript={transcript.data} error={transcript.error} onRetry={() => transcript.refetch()}
              activePosition={activePosition} onSeek={seek}
            />
          </TabsContent>
          {/* Kept mounted so quiz answers, drafts and running jobs survive a tab change. */}
          <TabsContent value="summary" keepMounted className="text-base">
            <SummaryPanel
              summary={summary} loading={summaries.isPending} error={summaries.error} onRetry={() => summaries.refetch()}
              videoId={id} transcriptId={transcriptId} words={words} onWords={setChosenWords}
            />
          </TabsContent>
          <TabsContent value="notes" keepMounted className="text-base">
            <NotesPanel
              guide={guide} loading={guides.isPending} error={guides.error} onRetry={() => guides.refetch()}
              videoId={id} transcriptId={transcriptId} onSeek={seekTo}
            />
          </TabsContent>
          <TabsContent value="cards" keepMounted className="text-base">
            <CardsPanel
              guide={guide} loading={guides.isPending} error={guides.error} onRetry={() => guides.refetch()}
              videoId={id} transcriptId={transcriptId}
            />
          </TabsContent>
          <TabsContent value="quiz" keepMounted className="text-base">
            <QuizPanel
              quiz={quiz.data} loading={quizzes.isPending || (!!quizId && quiz.isPending)} error={quizzes.error ?? quiz.error}
              onRetry={() => { quizzes.refetch(); if (quizId) quiz.refetch(); }}
              videoId={id} transcriptId={transcriptId} level={level} onLevel={setChosenLevel}
            />
          </TabsContent>
          <TabsContent value="chat" keepMounted className="text-base"><ChatPanel videoId={id} transcriptId={transcriptId} onSeek={seekTo} /></TabsContent>
        </Tabs>
      </div>
    </div>
  );
}
