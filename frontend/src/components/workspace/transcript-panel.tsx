"use client";

import { Search } from "lucide-react";
import { memo, useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import { ErrorState } from "@/components/states";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { plural, timecode } from "@/lib/format";
import { splitMatches } from "@/lib/search";
import type { Segment, Transcript } from "@/lib/types";
import { cn } from "@/lib/utils";

function Highlighted({ text, query }: { text: string; query: string }) {
  return splitMatches(text, query).map((part, i) =>
    part.match ? <mark key={i} className="rounded-sm bg-highlight text-highlight-foreground">{part.text}</mark> : part.text);
}

const Row = memo(function Row({ segment, active, query, onSeek }: {
  segment: Segment; active: boolean; query: string; onSeek: (s: Segment) => void;
}) {
  return (
    <li data-position={segment.position}>
      <button
        type="button"
        onClick={() => onSeek(segment)}
        aria-current={active ? "true" : undefined}
        className={cn(
          "flex w-full gap-4 rounded-lg border-l-3 border-transparent px-3 py-2 text-left text-[0.95rem] leading-relaxed outline-none hover:bg-accent focus-visible:ring-3 focus-visible:ring-ring/50",
          active && "border-highlight bg-accent",
        )}
      >
        <span className="w-12 shrink-0 pt-0.5 font-mono text-xs leading-relaxed text-muted-foreground">
          <span className="sr-only">Play from </span>{timecode(segment.start_seconds)}
        </span>
        <span><Highlighted text={segment.text} query={query} /></span>
      </button>
    </li>
  );
});

export function TranscriptPanel({ transcript, error, onRetry, activePosition, onSeek }: {
  transcript?: Transcript; error: Error | null; onRetry: () => void;
  activePosition: number; onSeek: (segment: Segment) => void;
}) {
  const [search, setSearch] = useState("");
  const [follow, setFollow] = useState(true);
  const query = useDeferredValue(search.trim());
  const list = useRef<HTMLDivElement>(null);
  const rows = useMemo(
    () => transcript?.segments.filter((s) => !query || s.text.toLowerCase().includes(query.toLowerCase())) ?? [],
    [transcript, query],
  );

  useEffect(() => {
    if (!follow || query || activePosition < 0) return;
    const box = list.current;
    const row = box?.querySelector<HTMLElement>(`[data-position="${activePosition}"]`);
    if (!box || !row) return;
    // Scroll only this list; scrollIntoView would move the whole page.
    const offset = row.getBoundingClientRect().top - box.getBoundingClientRect().top;
    box.scrollTo({ top: box.scrollTop + offset - box.clientHeight / 3, behavior: "smooth" });
  }, [activePosition, follow, query]);

  if (error) return <ErrorState message={error.message} onRetry={onRetry} />;
  if (!transcript) {
    return (
      <div className="space-y-4" role="status" aria-label="Loading transcript">
        <Skeleton className="h-10" />
        {[90, 75, 85, 60, 80].map((w) => <Skeleton key={w} className="h-5" style={{ width: `${w}%` }} />)}
      </div>
    );
  }
  if (!transcript.segments.length) {
    return <p className="max-h-[65dvh] overflow-y-auto leading-relaxed whitespace-pre-wrap">{transcript.text || "No speech was found in this video."}</p>;
  }

  return (
    <div>
      <div className="relative">
        <Search className="pointer-events-none absolute top-3 left-3 size-4 text-muted-foreground" aria-hidden="true" />
        <Input type="search" aria-label="Search transcript" placeholder="Search the transcript" className="pl-9" value={search} onChange={(e) => setSearch(e.target.value)} />
      </div>
      <div className="mt-3 mb-2 flex items-center justify-between text-sm text-muted-foreground">
        <p role="status">{query ? plural(rows.length, "matching line") : plural(transcript.word_count, "word")}</p>
        <label className="flex cursor-pointer items-center gap-2">
          <input type="checkbox" className="size-4 accent-primary" checked={follow} onChange={(e) => setFollow(e.target.checked)} />
          Follow along
        </label>
      </div>
      {rows.length ? (
        <div ref={list} className="-mx-2 max-h-[60dvh] overflow-y-auto overscroll-contain px-2 py-1 lg:max-h-[calc(100dvh-19rem)]">
          <ol>
            {rows.map((s) => <Row key={s.position} segment={s} active={s.position === activePosition} query={query} onSeek={onSeek} />)}
          </ol>
        </div>
      ) : (
        <p className="py-10 text-center text-sm text-muted-foreground">Nobody says “{query}” in this video.</p>
      )}
    </div>
  );
}
