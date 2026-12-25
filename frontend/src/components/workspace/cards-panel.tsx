"use client";

import { Layers } from "lucide-react";
import { useRef, useState } from "react";
import { ErrorState, InlineError } from "@/components/states";
import { Button } from "@/components/ui/button";
import { GeneratePrompt, PanelSkeleton } from "@/components/workspace/generate";
import { plural, waitLabel } from "@/lib/format";
import { useGenerate, useReviewCard } from "@/lib/queries";
import type { Flashcard, Rating, StudyGuide } from "@/lib/types";

const RATINGS: Record<Rating, string> = { again: "Forgot", good: "Knew it", easy: "Easy" };

export function CardsPanel({ guide, loading, error, onRetry, videoId, transcriptId }: {
  guide?: StudyGuide; loading: boolean; error: Error | null; onRetry: () => void; videoId: string; transcriptId?: string;
}) {
  const generation = useGenerate("study_guide", videoId, transcriptId);
  if (error) return <ErrorState message={error.message} onRetry={onRetry} />;
  if (loading) return <PanelSkeleton label="Loading flashcards" />;
  if (!guide) {
    return (
      <GeneratePrompt
        generation={generation} disabled={!transcriptId} icon={Layers} title="No flashcards yet"
        description="They’re created together with study notes. Review them, and the ones you find hard come back sooner."
        action="Create flashcards"
      />
    );
  }
  return <Deck key={guide.id} cards={guide.flashcards} videoId={videoId} />;
}

function Deck({ cards, videoId }: { cards: Flashcard[]; videoId: string }) {
  const [queue, setQueue] = useState<string[] | null>(null); // card ids left in this session
  const [finished, setFinished] = useState(false);
  const [open, setOpen] = useState(false);
  const review = useReviewCard(videoId);
  const focus = useRef<HTMLHeadingElement>(null);
  const answer = useRef<HTMLDivElement>(null);
  const focusHeading = () => requestAnimationFrame(() => focus.current?.focus());

  const due = cards.filter((c) => c.due);
  const start = (chosen: Flashcard[]) => {
    setQueue(chosen.map((c) => c.id));
    setOpen(false);
    review.reset();
    focusHeading();
  };
  const card = queue && cards.find((c) => c.id === queue[0]);

  if (card) {
    const rate = (rating: Rating) =>
      review.mutate({ id: card.id, rating }, {
        onSuccess: () => {
          // A forgotten card comes round again before the session ends.
          const left = rating === "again" ? [...queue.slice(1), card.id] : queue.slice(1);
          setQueue(left.length ? left : null);
          setFinished(!left.length);
          setOpen(false);
          focusHeading();
        },
      });
    return (
      <div>
        <div className="flex items-center justify-between text-sm text-muted-foreground">
          <p>{plural(queue.length, "card")} left</p>
          <Button variant="ghost" size="sm" onClick={() => { setQueue(null); setFinished(false); }}>Stop</Button>
        </div>
        <div className="mt-3 rounded-xl border bg-card p-6">
          <h2 ref={focus} tabIndex={-1} className="text-lg font-semibold break-words outline-none">{card.front}</h2>
          {open && <div ref={answer} tabIndex={-1} className="mt-4 border-t pt-4 leading-relaxed break-words outline-none">{card.back}</div>}
        </div>
        {open ? (
          <div className="mt-4 grid grid-cols-3 gap-2" role="group" aria-label="How well did you know it?">
            {(Object.keys(RATINGS) as Rating[]).map((rating) => (
              <Button key={rating} variant="outline" className="h-auto flex-col gap-0.5 py-2" disabled={review.isPending} onClick={() => rate(rating)}>
                {RATINGS[rating]}
                <span className="text-xs font-normal text-muted-foreground">{waitLabel(card.next_minutes[rating])}</span>
              </Button>
            ))}
          </div>
        ) : (
          <Button className="mt-4 w-full" onClick={() => { setOpen(true); requestAnimationFrame(() => answer.current?.focus()); }}>Show answer</Button>
        )}
        {review.error && <div className="mt-4"><InlineError>{review.error.message}</InlineError></div>}
      </div>
    );
  }

  const mastered = cards.filter((c) => c.box >= 4).length;
  const nextUp = cards.reduce((a, b) => (a.due_at < b.due_at ? a : b));
  return (
    <div>
      <div className="rounded-xl border bg-card p-6">
        <h2 ref={focus} tabIndex={-1} className="text-lg font-semibold outline-none">
          {finished && !due.length ? "All done for now" : due.length ? `${plural(due.length, "card")} to review` : "Nothing to review right now"}
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          {due.length ? `${mastered} of ${cards.length} mastered.` : `Next review: ${new Date(nextUp.due_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}. ${mastered} of ${cards.length} mastered.`}
        </p>
        <div className="mt-5">
          {due.length ? <Button onClick={() => start(due)}>Start review</Button> : <Button variant="outline" onClick={() => start(cards)}>Practise all cards</Button>}
        </div>
      </div>
      <details className="mt-6 text-sm">
        <summary className="cursor-pointer rounded-md font-medium outline-none focus-visible:ring-3 focus-visible:ring-ring/50">See all {plural(cards.length, "card")}</summary>
        <dl className="mt-3 divide-y">
          {cards.map((c) => <div key={c.id} className="py-3 break-words"><dt className="font-medium">{c.front}</dt><dd className="mt-1 text-muted-foreground">{c.back}</dd></div>)}
        </dl>
      </details>
    </div>
  );
}
