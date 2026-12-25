"use client";

import { NotebookPen, RefreshCw } from "lucide-react";
import { ErrorState } from "@/components/states";
import {
  AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { GeneratePrompt, GenerateStatus, PanelSkeleton } from "@/components/workspace/generate";
import { timecode } from "@/lib/format";
import { useGenerate } from "@/lib/queries";
import type { StudyGuide } from "@/lib/types";

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mt-9 first:mt-0">
      <h2 className="mb-3 text-lg font-semibold">{title}</h2>
      {children}
    </section>
  );
}

const list = "list-disc space-y-2 pl-5 marker:text-muted-foreground";

export function NotesPanel({ guide, loading, error, onRetry, videoId, transcriptId, onSeek }: {
  guide?: StudyGuide; loading: boolean; error: Error | null; onRetry: () => void; videoId: string; transcriptId?: string;
  onSeek: (seconds: number) => void;
}) {
  const generation = useGenerate("study_guide", videoId, transcriptId);
  if (error) return <ErrorState message={error.message} onRetry={onRetry} />;
  if (loading) return <PanelSkeleton label="Loading study notes" />;
  if (!guide) {
    return (
      <GeneratePrompt
        generation={generation} disabled={!transcriptId} icon={NotebookPen} title="No study notes yet"
        description="Get chapter summaries, key takeaways, notes, definitions, formulas and flashcards from the transcript."
        action="Create study notes"
      />
    );
  }
  return (
    <div className="max-w-prose leading-relaxed break-words">
      <Section title="Key takeaways">
        <ul className={list}>{guide.takeaways.map((t, i) => <li key={i}>{t}</li>)}</ul>
      </Section>
      <Section title="Chapters">
        <ol className="space-y-5">
          {guide.chapters.map((c, i) => (
            <li key={i}>
              <h3 className="font-semibold">
                {c.start_seconds === null ? c.title : (
                  <button type="button" onClick={() => onSeek(c.start_seconds!)} className="group -mx-1 flex items-baseline gap-3 rounded-md px-1 text-left outline-none focus-visible:ring-3 focus-visible:ring-ring/50">
                    <span className="font-mono text-xs font-normal text-muted-foreground"><span className="sr-only">Play from </span>{timecode(c.start_seconds)}</span>
                    <span className="underline-offset-4 group-hover:underline">{c.title}</span>
                  </button>
                )}
              </h3>
              <p className="mt-1">{c.summary}</p>
            </li>
          ))}
        </ol>
      </Section>
      <Section title="Study notes">
        {guide.notes.map((n, i) => (
          <div key={i} className="mt-5 first:mt-0">
            <h3 className="mb-2 font-semibold">{n.heading}</h3>
            <ul className={list}>{n.points.map((p, j) => <li key={j}>{p}</li>)}</ul>
          </div>
        ))}
      </Section>
      {guide.definitions.length > 0 && (
        <Section title="Definitions">
          <dl className="space-y-3">
            {guide.definitions.map((d, i) => <div key={i}><dt className="font-semibold">{d.term}</dt><dd>{d.definition}</dd></div>)}
          </dl>
        </Section>
      )}
      {guide.formulas.length > 0 && (
        <Section title="Formulas">
          <ul className="space-y-4">
            {guide.formulas.map((f, i) => (
              <li key={i}>
                <h3 className="font-semibold">{f.name}</h3>
                <p className="my-1.5 rounded-lg bg-muted px-3 py-2 font-mono text-[0.95em]">{f.formula}</p>
                {f.explanation && <p>{f.explanation}</p>}
              </li>
            ))}
          </ul>
        </Section>
      )}
      <div className="mt-8 flex flex-wrap items-center gap-3 border-t pt-4">
        <AlertDialog>
          <AlertDialogTrigger render={<Button variant="outline" size="sm" disabled={generation.busy || !transcriptId} />}><RefreshCw /> Write new notes</AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Replace these notes?</AlertDialogTitle>
              <AlertDialogDescription>You’ll get new notes and new flashcards. The current ones are deleted, along with your progress on these cards.</AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Cancel</AlertDialogCancel>
              <AlertDialogCancel variant="destructive" onClick={() => generation.start(true)}>Replace notes</AlertDialogCancel>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
        <GenerateStatus generation={generation} />
      </div>
    </div>
  );
}
